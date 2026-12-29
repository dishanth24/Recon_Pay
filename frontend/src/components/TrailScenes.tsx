/** Original 3D-style isometric SVG scenes & coins for The Money Trail. */

export function Coin3D({
  tone = "orange",
  size = 44,
  className = "",
}: {
  tone?: "orange" | "emerald" | "charcoal";
  size?: number;
  className?: string;
}) {
  const palette =
    tone === "emerald"
      ? { top: "#34D399", face: "#059669", side: "#046C4E", ink: "#FFFFFF" }
      : tone === "charcoal"
      ? { top: "#3F3F46", face: "#1A1A1C", side: "#09090B", ink: "#F4F2EE" }
      : { top: "#FF8559", face: "#FF4F17", side: "#C83509", ink: "#FFFFFF" };

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      className={className}
      aria-hidden="true"
    >
      <ellipse cx="32" cy="40" rx="22" ry="13" fill={palette.side} />
      <rect x="10" y="28" width="44" height="12" fill={palette.side} />
      <ellipse cx="32" cy="28" rx="22" ry="13" fill={palette.face} />
      <ellipse cx="32" cy="26.5" rx="18" ry="10" fill={palette.top} opacity="0.55" />
      <ellipse cx="32" cy="28" rx="16.5" ry="9" stroke={palette.ink} strokeOpacity="0.45" strokeWidth="1.8" />
      <text
        x="32"
        y="32"
        textAnchor="middle"
        fill={palette.ink}
        fontSize="13"
        fontWeight="800"
        fontFamily="JetBrains Mono, monospace"
      >
        ₹
      </text>
    </svg>
  );
}

export function SceneShop() {
  return (
    <svg viewBox="0 0 220 170" fill="none" className="h-auto w-full" aria-hidden="true">
      {/* Isometric pedestal */}
      <path d="M110 150L28 112L110 74L192 112L110 150Z" fill="#E5E1D8" />
      <path d="M28 112V124L110 162V150L28 112Z" fill="#D4CFC3" />
      <path d="M192 112V124L110 162V150L192 112Z" fill="#C4BEB0" />
      {/* Isometric store crate / counter */}
      <path d="M110 124L62 102V64L110 86V124Z" fill="#2A2A2E" />
      <path d="M110 124L158 102V64L110 86V124Z" fill="#1A1A1C" />
      <path d="M110 86L62 64L110 42L158 64L110 86Z" fill="#FFFFFF" stroke="#1A1A1C" strokeWidth="2" />
      {/* Awning stripes */}
      <path d="M56 58L110 34L164 58L152 67L110 48L68 67L56 58Z" fill="#FF4F17" />
      <path d="M78 48L98 39L108 49L88 58L78 48Z" fill="#FFF0EB" />
      <path d="M122 39L142 48L132 58L112 49L122 39Z" fill="#FFF0EB" />
      {/* Floating tag */}
      <g transform="translate(136 16)">
        <rect x="0" y="0" width="52" height="28" rx="8" fill="#1A1A1C" />
        <text x="26" y="18" textAnchor="middle" fill="#FFFFFF" fontSize="12" fontWeight="800" fontFamily="JetBrains Mono, monospace">
          ₹100
        </text>
      </g>
    </svg>
  );
}

export function SceneMistake() {
  return (
    <svg viewBox="0 0 220 170" fill="none" className="h-auto w-full" aria-hidden="true">
      <path d="M110 150L28 112L110 74L192 112L110 150Z" fill="#FFE6DC" />
      <path d="M28 112V124L110 162V150L28 112Z" fill="#F9C5B2" />
      <path d="M192 112V124L110 162V150L192 112Z" fill="#F2AE96" />
      {/* Ticket card (left) */}
      <g transform="translate(30 34)">
        <rect width="68" height="82" rx="10" fill="#FFFFFF" stroke="#1A1A1C" strokeWidth="2" />
        <rect x="10" y="14" width="32" height="6" rx="3" fill="#059669" />
        <rect x="10" y="28" width="48" height="5" rx="2.5" fill="#D6D3CD" />
        <rect x="10" y="39" width="38" height="5" rx="2.5" fill="#D6D3CD" />
        <rect x="10" y="54" width="48" height="16" rx="5" fill="#E7F7F0" />
        <text x="34" y="66" textAnchor="middle" fill="#046C4E" fontSize="10" fontWeight="800" fontFamily="JetBrains Mono, monospace">
          TICKET
        </text>
      </g>
      {/* Crossed jump arrow */}
      <path d="M104 68C118 46 130 46 138 56" stroke="#FF4F17" strokeWidth="3.5" strokeLinecap="round" strokeDasharray="5 4" />
      <circle cx="116" cy="54" r="10" fill="#FF4F17" />
      <path d="M112 50L120 58M120 50L112 58" stroke="#FFFFFF" strokeWidth="2.4" strokeLinecap="round" />
      {/* Wrong tag (right) */}
      <g transform="translate(122 46)">
        <rect width="68" height="72" rx="12" fill="#1A1A1C" />
        <rect x="8" y="8" width="52" height="18" rx="6" fill="#FF4F17" />
        <text x="34" y="21" textAnchor="middle" fill="#FFFFFF" fontSize="10" fontWeight="800" fontFamily="JetBrains Mono, monospace">
          WRONG
        </text>
        <text x="34" y="50" textAnchor="middle" fill="#FF8559" fontSize="17" fontWeight="800" fontFamily="JetBrains Mono, monospace">
          ₹140
        </text>
      </g>
    </svg>
  );
}

export function SceneOrders() {
  return (
    <svg viewBox="0 0 220 170" fill="none" className="h-auto w-full" aria-hidden="true">
      <path d="M110 150L28 112L110 74L192 112L110 150Z" fill="#E5E1D8" />
      {/* Back faded excluded receipts */}
      <g opacity="0.5">
        <rect x="34" y="50" width="70" height="72" rx="10" fill="#FFFFFF" stroke="#B8B3A8" strokeWidth="2" transform="rotate(-8 34 50)" />
      </g>
      {/* Front active orange-flagged orders */}
      <rect x="64" y="42" width="84" height="86" rx="12" fill="#FFFFFF" stroke="#1A1A1C" strokeWidth="2" />
      <rect x="76" y="56" width="60" height="8" rx="4" fill="#FF4F17" />
      <rect x="76" y="74" width="44" height="5" rx="2.5" fill="#D4CFC3" />
      <rect x="76" y="86" width="52" height="5" rx="2.5" fill="#D4CFC3" />
      <rect x="76" y="100" width="60" height="16" rx="6" fill="#FFF0EB" stroke="#FF4F17" strokeWidth="1.5" />
      {/* Floating red dot badge */}
      <circle cx="152" cy="44" r="16" fill="#FF4F17" />
      <text x="152" y="49" textAnchor="middle" fill="#FFFFFF" fontSize="13" fontWeight="800" fontFamily="JetBrains Mono, monospace">
        +₹
      </text>
      {/* Secondary card */}
      <rect x="132" y="76" width="56" height="54" rx="10" fill="#1A1A1C" />
      <rect x="142" y="90" width="36" height="6" rx="3" fill="#FF8559" />
      <rect x="142" y="104" width="24" height="5" rx="2.5" fill="#52525B" />
    </svg>
  );
}

export function SceneAudit() {
  return (
    <svg viewBox="0 0 220 170" fill="none" className="h-auto w-full" aria-hidden="true">
      <path d="M110 150L28 112L110 74L192 112L110 150Z" fill="#FEF4E2" />
      <path d="M28 112V124L110 162V150L28 112Z" fill="#F6DFB3" />
      <path d="M192 112V124L110 162V150L192 112Z" fill="#EBD09B" />
      {/* Shield base */}
      <path
        d="M110 26L154 44V82C154 112 132 132 110 140C88 132 66 112 66 82V44L110 26Z"
        fill="#1A1A1C"
      />
      <path
        d="M110 38L142 51V81C142 103 126 119 110 126C94 119 78 103 78 81V51L110 38Z"
        fill="#059669"
      />
      <path d="M95 82L106 93L127 70" stroke="#FFFFFF" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
      {/* Side hash bar */}
      <rect x="148" y="96" width="46" height="24" rx="8" fill="#FFFFFF" stroke="#1A1A1C" strokeWidth="2" />
      <text x="171" y="112" textAnchor="middle" fill="#1A1A1C" fontSize="10" fontWeight="800" fontFamily="JetBrains Mono, monospace">
        PASS
      </text>
    </svg>
  );
}

export function SceneWallet() {
  return (
    <svg viewBox="0 0 220 170" fill="none" className="h-auto w-full" aria-hidden="true">
      <path d="M110 150L28 112L110 74L192 112L110 150Z" fill="#E7F7F0" />
      <path d="M28 112V124L110 162V150L28 112Z" fill="#C6EBD9" />
      <path d="M192 112V124L110 162V150L192 112Z" fill="#B1DFC9" />
      {/* Phone wallet */}
      <rect x="74" y="24" width="72" height="118" rx="16" fill="#1A1A1C" />
      <rect x="81" y="34" width="58" height="96" rx="10" fill="#FBFAF8" />
      <rect x="89" y="48" width="42" height="32" rx="8" fill="#059669" />
      <text x="110" y="69" textAnchor="middle" fill="#FFFFFF" fontSize="14" fontWeight="800" fontFamily="JetBrains Mono, monospace">
        ₹0
      </text>
      <rect x="89" y="90" width="42" height="8" rx="4" fill="#E7F7F0" />
      <rect x="89" y="104" width="30" height="6" rx="3" fill="#D4CFC3" />
      {/* Emerald coins landing */}
      <g transform="translate(30 34)">
        <Coin3D tone="emerald" size={42} />
      </g>
      <g transform="translate(148 56)">
        <Coin3D tone="emerald" size={38} />
      </g>
    </svg>
  );
}
