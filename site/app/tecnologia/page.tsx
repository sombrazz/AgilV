import SectionPage from "../../components/SectionPage";
export const metadata = { title: "Tecnologia" };
export default function Page() {
  return <SectionPage params={Promise.resolve({ section: "tecnologia" })} />;
}
