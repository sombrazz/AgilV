import Site, {type Route} from "./Site";
import {readFile} from "node:fs/promises";
import path from "node:path";
import {MDXRemote} from "next-mdx-remote/rsc";
const routes={tecnologia:"Tecnologia",demo:"Simulação",docs:"Documentação",sobre:"Projeto",dashboard:"Painel de controle",setup:"Setup do Raspberry"};
type Props={params:Promise<{section:keyof typeof routes}>};
export default async function Page({params}:Props){
  const {section}=await params;
  if(section!=="docs")return <Site route={section as Route}/>;
  const docs=await Promise.all(["pt","en"].map(async lang=>{
    const source=await readFile(path.join(process.cwd(),"content",lang+".mdx"),"utf8");
    return <div key={lang} data-doc={lang}><MDXRemote source={source}/></div>;
  }));
  return <Site route="docs" docs={docs}/>;
}
