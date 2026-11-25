import SectionPage from "../../components/SectionPage";
export const metadata = { title: "Simulação" };
export default function Page() {
  return <SectionPage params={Promise.resolve({ section: "demo" })} />;
}
