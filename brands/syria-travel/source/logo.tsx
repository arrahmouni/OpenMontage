// Syria Travel — draft text-logo (wordmark) options. Pure type + vector, no AI generation.
import React from "react";
import { AbsoluteFill, Composition, continueRender, delayRender, registerRoot, staticFile } from "remotion";

const INK = "#0B0B0D";
const GOLD = "#D2AE6D";
const GOLD_LIGHT = "#EBD3A0";

const h = delayRender("fonts");
Promise.all([
  new FontFace("Playfair", `url(${staticFile("Playfair.ttf")})`, { weight: "400 900" }).load(),
  new FontFace("MontB", `url(${staticFile("Montserrat-Bold.ttf")})`).load(),
  new FontFace("MontM", `url(${staticFile("Montserrat-Medium.ttf")})`).load(),
]).then((f) => { f.forEach((x) => document.fonts.add(x)); continueRender(h); }).catch(() => continueRender(h));

// A: classic serif + thin rules + "VIP TRANSFER"
export const LogoA: React.FC<{ scale?: number }> = ({ scale = 1 }) => (
  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", transform: `scale(${scale})` }}>
    <div style={{ fontFamily: "Playfair", fontWeight: 700, fontSize: 96, color: "#fff", letterSpacing: 6, lineHeight: 1 }}>
      SYRIA <span style={{ color: GOLD }}>TRAVEL</span>
    </div>
    <div style={{ display: "flex", alignItems: "center", gap: 18, marginTop: 18 }}>
      <div style={{ width: 90, height: 2, background: GOLD }} />
      <div style={{ fontFamily: "MontM", fontSize: 26, color: GOLD_LIGHT, letterSpacing: 10 }}>VIP TRANSFER</div>
      <div style={{ width: 90, height: 2, background: GOLD }} />
    </div>
  </div>
);

// B: "ST" monogram in a gold pointed arch + stacked name
export const LogoB: React.FC<{ scale?: number }> = ({ scale = 1 }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 34, transform: `scale(${scale})` }}>
    <svg width={130} height={170} viewBox="0 0 130 170">
      <path d="M8 165 V72 C8 38 40 14 65 4 C90 14 122 38 122 72 V165 Z" fill="none" stroke={GOLD} strokeWidth={6} />
      <text x="65" y="120" textAnchor="middle" fontFamily="Playfair" fontWeight={700} fontSize={62} fill="#fff">ST</text>
    </svg>
    <div style={{ display: "flex", flexDirection: "column" }}>
      <div style={{ fontFamily: "MontB", fontSize: 84, color: "#fff", letterSpacing: 4, lineHeight: 1 }}>SYRIA</div>
      <div style={{ fontFamily: "MontM", fontSize: 50, color: GOLD, letterSpacing: 19, lineHeight: 1.3 }}>TRAVEL</div>
    </div>
  </div>
);

// C: route mark (airport dot -> dashed border -> home pin) under a bold sans name
type Pal = { a: string; b: string; line: string; sub: string; hole: string };
export const PALETTES: Record<string, Pal> = {
  gold: { a: "#FFFFFF", b: GOLD, line: GOLD, sub: GOLD_LIGHT, hole: INK },
  dark: { a: INK, b: "#B8914A", line: "#B8914A", sub: "#8A6B33", hole: "#FFFFFF" },
  white: { a: "#FFFFFF", b: "#FFFFFF", line: "#FFFFFF", sub: "#FFFFFF", hole: "rgba(0,0,0,0)" },
};
export const LogoC: React.FC<{ scale?: number; pal?: Pal }> = ({ scale = 1, pal = PALETTES.gold }) => (
  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", transform: `scale(${scale})` }}>
    <div style={{ fontFamily: "MontB", fontSize: 100, color: pal.a, letterSpacing: 1, lineHeight: 1 }}>
      Syria<span style={{ color: pal.b }}>Travel</span>
    </div>
    <svg width={560} height={60} viewBox="0 0 560 60" style={{ marginTop: 14 }}>
      <circle cx="16" cy="30" r="10" fill={pal.line} />
      <path d="M30 30 C140 0 200 60 280 30" stroke={pal.line} strokeWidth={5} fill="none" />
      <line x1="280" y1="8" x2="280" y2="52" stroke={pal.sub} strokeWidth={3} strokeDasharray="6 6" />
      <path d="M280 30 C360 0 420 60 522 32" stroke={pal.line} strokeWidth={5} fill="none" />
      <path d="M538 56 C530 44 523 36 523 26 a15 15 0 1 1 30 0 c0 10 -7 18 -15 30 Z" fill={pal.line} />
      <circle cx="538" cy="26" r="5.5" fill={pal.hole} />
    </svg>
    <div style={{ fontFamily: "MontM", fontSize: 26, color: pal.sub, letterSpacing: 8, marginTop: 6 }}>TÜRKİYE ⇄ SURİYE · VIP</div>
  </div>
);

const Sheet: React.FC = () => (
  <AbsoluteFill style={{ background: INK }}>
    {[LogoA, LogoB, LogoC].map((L, i) => (
      <div key={i} style={{ position: "absolute", top: 120 + i * 560, left: 0, right: 0, height: 440, display: "flex", alignItems: "center", justifyContent: "center", borderBottom: i < 2 ? "1px solid #222" : "none" }}>
        <div style={{ position: "absolute", top: 0, left: 50, fontFamily: "MontB", fontSize: 40, color: "#555" }}>{"ABC"[i]}</div>
        <L />
      </div>
    ))}
  </AbsoluteFill>
);

const LogoExport: React.FC<{ variant: string }> = ({ variant }) => (
  <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
    <LogoC scale={2} pal={PALETTES[variant]} />
  </AbsoluteFill>
);

registerRoot(() => (
  <>
    <Composition id="LogoSheet" component={Sheet} durationInFrames={1} fps={30} width={1080} height={1920} />
    <Composition id="LogoExport" component={LogoExport} durationInFrames={1} fps={30} width={1400} height={560} defaultProps={{ variant: "gold" }} />
  </>
));
