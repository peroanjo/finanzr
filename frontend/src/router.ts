import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "./stores/session";
import AppShell from "./components/AppShell.vue";
import {
  LEGACY_PATH_TO_TEMPLATE_KEY,
  resolveLegacyRedirectTarget,
} from "./domain/sections";

const legacyPaths = Object.keys(LEGACY_PATH_TO_TEMPLATE_KEY).map((path) =>
  path.replace(/^\//, ""),
);

export const router = createRouter({
  history: createWebHistory("/app/"),
  routes: [
    {
      path: "/setup",
      component: () => import("./views/SetupView.vue"),
      meta: { public: true },
    },
    {
      path: "/login",
      component: () => import("./views/LoginView.vue"),
      meta: { public: true },
    },
    ...(import.meta.env.DEV
      ? [
          {
            path: "/design-preview",
            component: () => import("./views/DesignPreviewView.vue"),
            meta: { public: true },
          },
        ]
      : []),
    {
      path: "/",
      component: AppShell,
      children: [
        {
          path: "",
          component: () => import("./views/OverviewView.vue"),
          meta: { titleKey: "navigation.overview" },
        },
        {
          path: "s/:slug",
          name: "section",
          component: () => import("./views/SectionRouteView.vue"),
          meta: { dynamicSection: true },
        },
        {
          path: "portfolio",
          redirect: { path: "/", query: { tab: "positions" } },
        },
        {
          path: "divisas",
          component: () => import("./views/CurrenciesView.vue"),
          meta: { titleKey: "navigation.currencies" },
        },
        {
          path: "analisis/:boardId?",
          component: () => import("./views/AnalyticsView.vue"),
          meta: { titleKey: "navigation.analytics" },
        },
        ...legacyPaths.map((legacyPath) => ({
          path: legacyPath,
          component: () => import("./views/SectionRouteView.vue"),
          meta: { legacyRedirect: true },
        })),
        { path: "configuracion", redirect: "/" },
      ],
    },
  ],
});

router.beforeEach(async (to) => {
  const session = useSessionStore();
  if (session.loading) await session.restore();
  if (session.needsSetup && !session.user) {
    if (to.path !== "/setup") return "/setup";
    return;
  }
  if (to.path === "/setup") return session.user ? "/" : "/login";
  if (!to.meta.public && !session.user) return "/login";
  if (to.path === "/login" && session.user) return "/";
  const normalizedPath = to.path.replace(/\/+$/, "") || "/";
  if (normalizedPath in LEGACY_PATH_TO_TEMPLATE_KEY) {
    return resolveLegacyRedirectTarget(normalizedPath, session.activeSections);
  }
});
