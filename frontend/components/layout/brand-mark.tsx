export function BrandMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <rect width="40" height="40" rx="11" fill="#0B1424" />
      <path d="M8 27h9l12-15h5M8 20h7l8-10h8" stroke="#38D9E6" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
      <path d="m17 27 5 3 10-12" stroke="#F1F5F9" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
