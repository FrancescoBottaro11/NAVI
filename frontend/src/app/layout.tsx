import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "@fontsource/barlow-semi-condensed/400.css";
import "@fontsource/barlow-semi-condensed/500.css";
import "@fontsource/barlow-semi-condensed/600.css";
import "@fontsource/old-standard-tt/400-italic.css";
import "./globals.css";
import { Guscio } from "@/components/Guscio";

export const metadata: Metadata = { title: "Navi", description: "Legge i dati dei motori, spiega gli sprechi e consiglia le regolazioni." };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

// Il tema si mette prima del primo disegno, così la pagina non lampeggia
const TEMA = `try{var t=localStorage.getItem("navi-tema")}catch(e){}document.documentElement.dataset.tema=t||(matchMedia("(prefers-color-scheme: dark)").matches?"notte":"giorno")`;

export default function Radice({ children }: { children: ReactNode }) {
  return <html lang="it" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: TEMA }} /></head><body><Guscio>{children}</Guscio></body></html>;
}
