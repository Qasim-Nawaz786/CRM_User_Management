import { Plus_Jakarta_Sans } from "next/font/google";
import { SessionProvider } from "@/components/Session";
import "./globals.css";

const font = Plus_Jakarta_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"] });

export const metadata = {
  title: "Westcrew Networks CRM",
  description: "Internal CRM for attendance, people, tasks, and payroll.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" className={font.className}>
      <body>
        <a className="skip-link" href="#content">
          Skip to content
        </a>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
