import { cn } from "@/lib/cn";

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn("animate-pulse rounded-xl bg-ink-900/[0.06]", className)}
    />
  );
}

export function PageSkeleton() {
  return (
    <div className="space-y-6" aria-label="Loading" role="status">
      <div className="space-y-3">
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-10 w-96 max-w-full" />
        <Skeleton className="h-4 w-72 max-w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-32 rounded-[1.35rem]" />
        ))}
      </div>
      <Skeleton className="h-72 rounded-[1.35rem]" />
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="rounded-[1.35rem] border border-[#f4bfcd] bg-[#fdeaef]/60 p-8 text-center"
    >
      <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-[#a11d3c]">Error</p>
      <h2 className="mt-2 text-lg font-semibold text-ink-900">{title}</h2>
      <p className="mx-auto mt-1.5 max-w-lg text-sm leading-relaxed text-ink-600">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-5 rounded-full border border-ink-900/15 bg-white px-5 py-2 text-sm font-semibold text-ink-800 transition-colors hover:border-ink-900/30"
        >
          Try again
        </button>
      ) : null}
    </div>
  );
}
