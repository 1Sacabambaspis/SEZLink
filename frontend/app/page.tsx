import showcase from "@/data/showcase.json";
import { LandingView, type ShowcaseData } from "@/components/landing/LandingView";

export default function HomePage() {
  return <LandingView initial={showcase as unknown as ShowcaseData} />;
}
