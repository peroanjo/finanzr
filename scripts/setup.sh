#!/bin/sh
# Interactive installer for self-hosting Finanzr with prebuilt GHCR images.
# Generates cryptographic secrets in .env, downloads compose.release.yaml if
# needed, and starts the Docker Compose stack.
set -eu

REPO_URL="https://github.com/peroanjo/finanzr"
RAW_BASE_URL="https://raw.githubusercontent.com/peroanjo/finanzr/main"

target_dir="./finanzr"
mode=""
host=""
port="8080"
image_tag="latest"
compose_source=""
non_interactive=0
no_start=0
force=0

usage() {
    cat <<'EOF'
Usage: setup.sh [options]

Prepare a self-hosted Finanzr Docker Compose installation with generated secrets.

Options:
  --dir <path>             Target installation directory (default: ./finanzr)
  --mode <local|lan|https> Network mode:
                             local - this machine only on 127.0.0.1 (HTTP)
                             lan   - trusted local network on 0.0.0.0 (HTTP)
                             https - public domain behind an HTTPS reverse proxy
  --host <hostname|ip>     Hostname or IP (required for https, optional for lan)
  --port <port>            HTTP port on host (default: 8080)
  --tag <image-tag>        Container image tag on GHCR (default: latest)
  --compose-source <path>  Local path to compose.release.yaml (skips download)
  --non-interactive        Use provided flags/defaults without prompting
  --no-start               Write files only; do not pull or start containers
  --force                  Overwrite an existing .env file
  -h, --help               Show this help message
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dir)
            target_dir=${2:?Missing value for --dir}
            shift 2
            ;;
        --mode)
            mode=${2:?Missing value for --mode}
            shift 2
            ;;
        --host)
            host=${2:?Missing value for --host}
            shift 2
            ;;
        --port)
            port=${2:?Missing value for --port}
            shift 2
            ;;
        --tag)
            image_tag=${2:?Missing value for --tag}
            shift 2
            ;;
        --compose-source)
            compose_source=${2:?Missing value for --compose-source}
            shift 2
            ;;
        --non-interactive)
            non_interactive=1
            shift
            ;;
        --no-start)
            no_start=1
            shift
            ;;
        --force)
            force=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

prompt_default() {
    prompt_label=$1
    prompt_default_value=$2
    printf '%s [%s]: ' "$prompt_label" "$prompt_default_value" >&2
    IFS= read -r reply || true
    if [ -n "$reply" ]; then
        printf '%s' "$reply"
    else
        printf '%s' "$prompt_default_value"
    fi
}

generate_hex() {
    bytes=$1
    if command -v python3 >/dev/null 2>&1; then
        python3 -c "import secrets; print(secrets.token_hex($bytes))"
    elif command -v openssl >/dev/null 2>&1; then
        openssl rand -hex "$bytes"
    else
        echo "Error: either python3 or openssl is required to generate secrets." >&2
        exit 1
    fi
}

generate_fernet_key() {
    if command -v python3 >/dev/null 2>&1; then
        python3 -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
    elif command -v openssl >/dev/null 2>&1; then
        openssl rand 32 | openssl base64 -A | tr '+/' '-_'
    else
        echo "Error: either python3 or openssl is required to generate a Fernet key." >&2
        exit 1
    fi
}

validate_port() {
    case "$1" in
        ''|*[!0-9]*)
            echo "Error: port must be a number between 1 and 65535 (got '$1')." >&2
            exit 1
            ;;
    esac
    if [ "$1" -lt 1 ] || [ "$1" -gt 65535 ]; then
        echo "Error: port must be between 1 and 65535 (got '$1')." >&2
        exit 1
    fi
}

download_file() {
    url=$1
    dest=$2
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$url" -o "$dest"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$dest" "$url"
    else
        echo "Error: curl or wget is required to download $url." >&2
        exit 1
    fi
}

if [ "$non_interactive" -eq 0 ] && [ -t 0 ]; then
    echo "Finanzr — guided self-hosted setup"
    echo ""
    target_dir=$(prompt_default "Installation directory" "$target_dir")
    if [ -z "$mode" ]; then
        echo "How will you access Finanzr?"
        echo "  1) This machine only (http://localhost) [recommended to start]"
        echo "  2) Trusted local network / LAN (HTTP on 0.0.0.0)"
        echo "  3) Public domain behind an HTTPS reverse proxy (Caddy/Nginx/Traefik/Cloudflare)"
        mode_choice=$(prompt_default "Select mode (1/2/3)" "1")
        case "$mode_choice" in
            1|local) mode="local" ;;
            2|lan) mode="lan" ;;
            3|https) mode="https" ;;
            *)
                echo "Error: invalid mode selection '$mode_choice'." >&2
                exit 1
                ;;
        esac
    fi
    if [ "$mode" = "lan" ] && [ -z "$host" ]; then
        host=$(prompt_default "LAN IP or hostname (e.g. 192.168.1.50 or nas.local)" "localhost")
    elif [ "$mode" = "https" ] && [ -z "$host" ]; then
        host=$(prompt_default "Public domain name (e.g. finanzr.example.com)" "")
    fi
    port=$(prompt_default "Host HTTP port" "$port")
else
    mode=${mode:-local}
fi

case "$mode" in
    local|lan|https) ;;
    *)
        echo "Error: --mode must be one of: local, lan, https (got '$mode')." >&2
        exit 1
        ;;
esac

if [ "$mode" = "https" ] && [ -z "$host" ]; then
    echo "Error: --host <domain> is required when --mode is https." >&2
    exit 1
fi

validate_port "$port"

if [ "$no_start" -eq 0 ]; then
    if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
        echo "Error: Docker with the Compose plugin ('docker compose') is required." >&2
        echo "Install Docker Engine first, then re-run this script." >&2
        exit 1
    fi
fi

mkdir -p "$target_dir"
env_file="$target_dir/.env"
compose_file="$target_dir/compose.release.yaml"

if [ -f "$env_file" ] && [ "$force" -ne 1 ]; then
    echo "Error: $env_file already exists." >&2
    echo "Refusing to overwrite it so your existing secrets and EXTERNAL_CREDENTIALS_KEY are preserved." >&2
    echo "Re-run with --force only if you intentionally want to regenerate .env." >&2
    exit 1
fi

# Locate or download compose.release.yaml
script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || true)
if [ -n "$compose_source" ]; then
    if [ ! -f "$compose_source" ]; then
        echo "Error: compose source file not found: $compose_source" >&2
        exit 1
    fi
    cp "$compose_source" "$compose_file"
elif [ ! -f "$compose_file" ]; then
    if [ -f "./compose.release.yaml" ]; then
        cp "./compose.release.yaml" "$compose_file"
    elif [ -n "$script_dir" ] && [ -f "$script_dir/../compose.release.yaml" ]; then
        cp "$script_dir/../compose.release.yaml" "$compose_file"
    else
        compose_url="$REPO_URL/releases/latest/download/compose.release.yaml"
        if [ "$image_tag" != "latest" ]; then
            compose_url="$REPO_URL/releases/download/$image_tag/compose.release.yaml"
        fi
        echo "Downloading compose.release.yaml..."
        if ! download_file "$compose_url" "$compose_file" 2>/dev/null; then
            download_file "$RAW_BASE_URL/compose.release.yaml" "$compose_file"
        fi
    fi
fi

postgres_password=$(generate_hex 16)
django_secret_key=$(generate_hex 32)
external_credentials_key=$(generate_fernet_key)

if [ -z "$postgres_password" ] || [ -z "$django_secret_key" ] || [ -z "$external_credentials_key" ]; then
    echo "Error: failed to generate required cryptographic secrets." >&2
    exit 1
fi

port_suffix=":$port"
if [ "$port" = "80" ]; then
    port_suffix=""
fi

case "$mode" in
    local)
        bind_address="127.0.0.1"
        lan_mode="1"
        forwarded_proto="http"
        allowed_hosts="localhost,127.0.0.1"
        csrf_origins="http://localhost${port_suffix},http://127.0.0.1${port_suffix}"
        access_url="http://localhost${port_suffix}/app/"
        ;;
    lan)
        bind_address="0.0.0.0"
        lan_mode="1"
        forwarded_proto="http"
        allowed_hosts="localhost,127.0.0.1"
        csrf_origins="http://localhost${port_suffix},http://127.0.0.1${port_suffix}"
        if [ -n "$host" ] && [ "$host" != "localhost" ] && [ "$host" != "127.0.0.1" ]; then
            allowed_hosts="${allowed_hosts},${host}"
            csrf_origins="${csrf_origins},http://${host}${port_suffix}"
            access_url="http://${host}${port_suffix}/app/"
        else
            access_url="http://localhost${port_suffix}/app/"
        fi
        ;;
    https)
        bind_address="127.0.0.1"
        lan_mode="0"
        forwarded_proto="https"
        allowed_hosts="$host"
        csrf_origins="https://${host}"
        access_url="https://${host}/app/"
        ;;
esac

umask 077
cat > "$env_file" <<EOF
# Generated by Finanzr setup.sh
# Keep this file private and back up EXTERNAL_CREDENTIALS_KEY securely:
# encrypted database backups cannot be restored without it.

FINANZR_IMAGE_TAG=${image_tag}

POSTGRES_DB=finanzr
POSTGRES_USER=finanzr
POSTGRES_PASSWORD=${postgres_password}

DJANGO_SECRET_KEY=${django_secret_key}
EXTERNAL_CREDENTIALS_KEY=${external_credentials_key}

FINANZR_BIND_ADDRESS=${bind_address}
FINANZR_PORT=${port}

FINANZR_LAN_MODE=${lan_mode}
FINANZR_FORWARDED_PROTO=${forwarded_proto}
DJANGO_ALLOWED_HOSTS=${allowed_hosts}
DJANGO_CSRF_TRUSTED_ORIGINS=${csrf_origins}

DJANGO_SECURE_SSL_REDIRECT=true
DJANGO_SECURE_HSTS_SECONDS=31536000

API_RATE_LIMIT=300
API_SENSITIVE_RATE_LIMIT=20
EOF
chmod 600 "$env_file"

echo ""
echo "Configuration written to $env_file (mode 600)."

if [ "$no_start" -eq 1 ]; then
    echo "Skipped starting containers (--no-start)."
    echo "Start manually with:"
    echo "  cd \"$target_dir\" && docker compose -f compose.release.yaml up -d"
    exit 0
fi

echo "Pulling Finanzr images and starting services..."
(
    cd "$target_dir"
    docker compose -f compose.release.yaml pull
    docker compose -f compose.release.yaml up -d
)

echo ""
echo "Finanzr is starting up!"
echo "  1. Open $access_url in your browser to create your administrator account."
if [ "$mode" = "https" ]; then
    echo "  2. Point your HTTPS reverse proxy to http://127.0.0.1:${port}."
    echo "  3. Save a secure backup copy of $env_file (especially EXTERNAL_CREDENTIALS_KEY)."
else
    echo "  2. Save a secure backup copy of $env_file (especially EXTERNAL_CREDENTIALS_KEY)."
fi
echo ""
echo "To update to a future release:"
echo "  cd \"$target_dir\" && docker compose -f compose.release.yaml pull && docker compose -f compose.release.yaml up -d"
