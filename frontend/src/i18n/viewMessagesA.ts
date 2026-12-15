import { defineMessageCatalog } from "./catalog";
import { investmentBalancesMessages } from "./investmentBalancesMessages";
import { overviewMessages } from "./overviewMessages";
import { portfolioMessages } from "./portfolioMessages";
import { savingsMessages } from "./savingsMessages";
import { shellMessages } from "./shellMessages";

export const viewMessagesA = defineMessageCatalog(
  {
    common: shellMessages.en.common,
    overview: overviewMessages.en.overview,
    savings: savingsMessages.en.savings,
    investmentBalances: investmentBalancesMessages.en.investmentBalances,
    portfolio: portfolioMessages.en.portfolio,
  },
  {
    common: shellMessages["es-ES"].common,
    overview: overviewMessages["es-ES"].overview,
    savings: savingsMessages["es-ES"].savings,
    investmentBalances: investmentBalancesMessages["es-ES"].investmentBalances,
    portfolio: portfolioMessages["es-ES"].portfolio,
  },
);
