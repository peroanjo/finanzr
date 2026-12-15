import { defineMessageCatalog } from "./catalog";
import { loginMessages } from "./loginMessages";
import { settingsMessages } from "./settingsMessages";
import { shellMessages } from "./shellMessages";

export const coreMessages = defineMessageCatalog(
  {
    common: shellMessages.en.common,
    locales: shellMessages.en.locales,
    navigation: shellMessages.en.navigation,
    shell: shellMessages.en.shell,
    login: loginMessages.en.login,
    settings: settingsMessages.en.settings,
    adminUsers: settingsMessages.en.adminUsers,
  },
  {
    common: shellMessages["es-ES"].common,
    locales: shellMessages["es-ES"].locales,
    navigation: shellMessages["es-ES"].navigation,
    shell: shellMessages["es-ES"].shell,
    login: loginMessages["es-ES"].login,
    settings: settingsMessages["es-ES"].settings,
    adminUsers: settingsMessages["es-ES"].adminUsers,
  },
);
