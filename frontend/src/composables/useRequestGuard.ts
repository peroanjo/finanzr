import { onScopeDispose } from "vue";

type IsCurrent = () => boolean;

export function useRequestGuard() {
  let generation = 0;
  let disposed = false;

  function invalidate() {
    generation += 1;
  }

  function capture(parentIsCurrent?: IsCurrent): IsCurrent {
    const captured = generation;
    return () =>
      !disposed && captured === generation && (parentIsCurrent?.() ?? true);
  }

  function start(parentIsCurrent?: IsCurrent): IsCurrent {
    invalidate();
    return capture(parentIsCurrent);
  }

  onScopeDispose(() => {
    disposed = true;
  });

  return { capture, start, invalidate };
}
