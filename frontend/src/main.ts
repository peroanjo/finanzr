import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import { router } from "./router";
import { i18n, registerMessages } from "./i18n";
import { shellMessages } from "./i18n/shellMessages";
import "@fontsource-variable/manrope";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";
import "./components/charts/chartTooltip.css";

registerMessages(shellMessages);

createApp(App).use(createPinia()).use(i18n).use(router).mount("#app");
