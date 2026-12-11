export default function Logo({ light = false }) {
  return (
    <span className="inline-flex items-center gap-3">
      <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
        <rect width="40" height="40" rx="10" fill="#E31E24" />
        <path d="M8 12 L14 28 L20 17 L26 28 L32 12" fill="none" stroke="white" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      <span className={light ? "text-white" : "text-[#0F3A5A]"}>
        <span className="block text-base font-bold leading-none">Westcrew</span>
        <span className="block text-xs tracking-[0.16em]">NETWORKS</span>
      </span>
    </span>
  );
}
