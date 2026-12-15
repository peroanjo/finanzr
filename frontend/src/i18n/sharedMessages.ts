import { balanceChartMessages } from "./balanceChartMessages";
import { defineMessageCatalog } from "./catalog";
import { designPreviewMessages } from "./designPreviewMessages";
import { investmentSharedMessages } from "./investmentSharedMessages";
import { shellMessages } from "./shellMessages";

export const sharedMessages = defineMessageCatalog(
  {
    shared: {
      ...investmentSharedMessages.en.shared,
      ...balanceChartMessages.en.shared,
      buildInfo: shellMessages.en.shared.buildInfo,
      designPreview: designPreviewMessages.en.shared.designPreview,
    },
  },
  {
    shared: {
      ...investmentSharedMessages["es-ES"].shared,
      ...balanceChartMessages["es-ES"].shared,
      buildInfo: shellMessages["es-ES"].shared.buildInfo,
      designPreview: designPreviewMessages["es-ES"].shared.designPreview,
    },
  },
);
