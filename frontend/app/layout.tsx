import type { Metadata } from "next";
import { IBM_Plex_Mono, Instrument_Serif, Manrope } from "next/font/google";
import "./globals.css";

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin"],
  display: "swap",
});

const ibmPlexMono = IBM_Plex_Mono({
  variable: "--font-ibm-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  display: "swap",
});

const instrumentSerif = Instrument_Serif({
  variable: "--font-instrument-serif",
  subsets: ["latin"],
  weight: "400",
  style: ["normal", "italic"],
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "Fog Mode — Connection intelligence for rail travel",
    template: "%s · Fog Mode",
  },
  description:
    "Fog Mode predicts whether you can catch your connecting train, explains the risk, and finds a feasible alternative before you miss it.",
  applicationName: "Fog Mode",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en" suppressHydrationWarning
      className={`${manrope.variable} ${ibmPlexMono.variable} ${instrumentSerif.variable} h-full antialiased`}
    >
      <head><script dangerouslySetInnerHTML={{__html:`try{for(const k of ["theme","mode"]){const v=localStorage.getItem("fog-"+k);if(v)document.documentElement.dataset[k]=v}}catch{}`}}/></head>
      <body className="min-h-full bg-mist-50 text-ink-900">{children}</body>
    </html>
  );
}
