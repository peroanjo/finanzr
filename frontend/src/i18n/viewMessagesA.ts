import { defineMessageCatalog } from "./catalog";
import { overviewMessages } from "./overviewMessages";
import { portfolioMessages } from "./portfolioMessages";
import { shellMessages } from "./shellMessages";

export const viewMessagesA = defineMessageCatalog(
  {
    common: shellMessages.en.common,
    overview: overviewMessages.en.overview,
    portfolio: portfolioMessages.en.portfolio,
  },
  {
    common: shellMessages["es-ES"].common,
    overview: overviewMessages["es-ES"].overview,
    portfolio: portfolioMessages["es-ES"].portfolio,
  },
);
