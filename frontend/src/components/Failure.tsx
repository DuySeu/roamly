import { useT } from "../i18n/LanguageProvider.tsx";
import { BUTTON } from "../styles/recipes.ts";

// An error line with a retry button
export function Failure({ message, onRetry }: { message: string; onRetry(): void }) {
  const t = useT();
  return (
    <div className="flex flex-wrap items-center gap-4 text-destructive" role="alert">
      <p>{message}</p>
      <button type="button" className={BUTTON.secondary} onClick={onRetry}>
        {t("common.retry")}
      </button>
    </div>
  );
}
