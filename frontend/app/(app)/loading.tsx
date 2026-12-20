import { BrandMark } from "@/components/layout/brand-mark";

export default function Loading() {
  return <div role="status" className="flex min-h-[40vh] flex-col items-center justify-center gap-3"><BrandMark className="h-12 w-12"/><span className="text-sm text-ink-500">Loading your journey…</span></div>;
}
