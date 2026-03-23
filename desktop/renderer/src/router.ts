import { createRouter, createWebHashHistory } from "vue-router";

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: "/",
      redirect: "/home",
    },
    {
      path: "/home",
      name: "home",
      component: () => import("@/views/HomeView.vue"),
    },
    {
      path: "/chat/:agentId?",
      name: "chat",
      component: () => import("@/views/ChatView.vue"),
    },
    {
      path: "/settings/:section?",
      name: "settings",
      component: () => import("@/views/SettingsView.vue"),
    },
    {
      path: "/setup",
      name: "setup",
      component: () => import("@/views/SetupWizard.vue"),
    },
    {
      path: "/plugins",
      name: "plugins",
      component: () => import("@/views/PluginsView.vue"),
    },
  ],
});

export default router;
