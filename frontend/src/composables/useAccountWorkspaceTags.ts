import { computed, type Ref } from "vue";

export function useAccountWorkspaceTags(
  accounts: Ref<{ workspace_id: string }[]>,
) {
  return computed(() => {
    const palette = [
      "var(--fz-source-manual-investments)",
      "var(--fz-source-crypto)",
      "var(--fz-source-stocks)",
      "var(--fz-source-crowdfunding)",
      "var(--fz-source-funds)",
    ];
    const ids = [
      ...new Set(accounts.value.map((account) => account.workspace_id)),
    ]
      .filter(Boolean)
      .sort();
    return new Map(
      ids.map((id, index) => [
        id,
        { color: palette[index % palette.length], number: index + 1 },
      ]),
    );
  });
}
