import SectionPage from "../../components/SectionPage";
import "./docs.css";
export const metadata = { title: "Documentação" };
export default function Page() {
  return <SectionPage params={Promise.resolve({ section: "docs" })} />;
}
