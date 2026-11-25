import SectionPage from "../../components/SectionPage";
export const metadata = { title: "Painel de controle" };
export default function Page() {
  return <SectionPage params={Promise.resolve({ section: "dashboard" })} />;
}
