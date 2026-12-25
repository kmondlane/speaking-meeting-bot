import { flower } from "@/components/partners/wreath";

/** A holly leaf, from its stalk to its tip. */
const HOLLY =
  "M0 0Q3 -5 8 -5L10 -10Q13 -6 18 -6L20 -11Q23 -6 27 -4L35 0L27 4Q23 6 20 11L18 6Q13 6 10 10L8 5Q3 5 0 0Z";
const FLOWER = flower(36, 26, 20, -90);

/**
 * A cut-paper sprig for a holiday, in the manner of the wreaths
 * (partners/wreath.ts): holly for Christmas, the wreath's own flower for the
 * others.
 */
export function Sprig({ occasionId, className }: { occasionId: string; className?: string }) {
  return (
    <svg viewBox="0 0 72 52" aria-hidden="true" className={className}>
      {occasionId.startsWith("christmas") ? (
        <>
          {[-158, -22].map((turn) => (
            <g key={turn} transform={`translate(36 32) rotate(${turn})`}>
              <path d={HOLLY} fill="#1C2A22" opacity="0.18" transform="translate(0.6 1.4)" />
              <path d={HOLLY} fill="#DCE8D3" />
              <path d="M4 0H29" stroke="#547D65" strokeWidth="1.2" strokeLinecap="round" />
            </g>
          ))}
          {[
            [36, 27],
            [30.5, 34],
            [41, 35],
          ].map(([x, y]) => (
            <circle key={`${x}`} cx={x} cy={y} r="5" fill="#C4503C" stroke="#4B7059" strokeWidth="1" />
          ))}
        </>
      ) : (
        FLOWER.map((shape, i) => <path key={i} {...shape} />)
      )}
    </svg>
  );
}
