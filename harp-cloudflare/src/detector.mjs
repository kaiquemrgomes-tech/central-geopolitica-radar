export const normalize = s => String(s??"").normalize("NFKC").toLowerCase().replace(/\s+/g," ").trim();
const plain = s => normalize(s).normalize("NFD").replace(/\p{M}/gu,"");
const ads = ["magfi","mag.fi","#publi","#ad","#publicidade","#patrocinado","#harp_proteger","publicidade paga","parceria paga","conteudo patrocinado","informe publicitario","link de afiliado","cupom","compre agora","oferta exclusiva","sponsored","paid partnership","utm_campaign=","affiliate=","referral="];
export function protectedPost(m,extra=""){
 const parts=[m.text,m.caption,...(m.entities??[]).map(x=>x.url),...(m.caption_entities??[]).map(x=>x.url),...(m.reply_markup?.inline_keyboard??[]).flat().flatMap(x=>[x.text,x.url])];
 const text=plain(parts.filter(Boolean).join(" "));
 return !normalize(m.text??m.caption)||Boolean(m.media_group_id||m.reply_to_message||m.external_reply||m.is_automatic_forward||m.pinned_message)||[...ads,...extra.split(",")].some(x=>plain(x)&&text.includes(plain(x)));
}
export function facts(s){return [...new Set(plain(s).match(/\d+(?:[.,:/-]\d+)*|\b(?:nao|nega|negou|desmente|confirmou|confirma|suposto|suposta|teria|alega|alegou|reivindica|corrigiu|atualizacao|segundo)\b/g)??[])].sort().join("|")}
export function similarity(a,b){const x=new Set(plain(a).match(/[\p{L}\p{N}]+/gu)??[]),y=new Set(plain(b).match(/[\p{L}\p{N}]+/gu)??[]);let n=0;for(const k of x)if(y.has(k))n++;return n/Math.max(1,x.size+y.size-n)}
export function signature(m){
 const links=[...(m.entities??[]),...(m.caption_entities??[])].filter(x=>x.url).map(x=>x.url).sort();
 return JSON.stringify([normalize(m.text??m.caption),links]);
}
