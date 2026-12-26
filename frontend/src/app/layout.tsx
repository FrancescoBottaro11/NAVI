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
import { Shell } from "@/components/Shell";

export const metadata: Metadata = { title: "NAVI", description: "Reads engine data, explains the waste and advises the settings." };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

// The theme is set before the first paint so the page does not flash. A choice saved under the old name is carried over.
const THEME = `try{var t=localStorage.getItem("navi-theme");if(!t){var o=localStorage.getItem("navi-tema");if(o){t=o==="notte"?"night":"day";localStorage.setItem("navi-theme",t);localStorage.removeItem("navi-tema")}}}catch(e){}document.documentElement.dataset.theme=t||(matchMedia("(prefers-color-scheme: dark)").matches?"night":"day")`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: THEME }} /></head><body><Shell>{children}</Shell></body></html>;
}
