import SectionPage from "../../components/SectionPage";
export const metadata = { title: "Projeto" };
export default function Page() {
  return <SectionPage params={Promise.resolve({ section: "sobre" })} />;
}
