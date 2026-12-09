/** Only publisher-issued releases for the exact target month are eligible. */
export function ismNewswireUrls(kind:'ism-services'|'ism-manufacturing',targetMonth:string,links:readonly {url:string;title:string}[]){
 const date=new Date(targetMonth+'-01T12:00:00Z');
 const month=date.toLocaleDateString('en-US',{month:'long',timeZone:'UTC'});
 const year=targetMonth.slice(0,4),sector=kind==='ism-services'?'Services':'Manufacturing';
 const title=new RegExp(`${month}\\s+${year}\\s+ISM.*${sector}.*PMI`,'i');
 return [...new Set(links.filter(link=>{
  try{const u=new URL(link.url);return u.hostname==='www.prnewswire.com'&&u.pathname.startsWith('/news-releases/')&&title.test(link.title);}catch{return false;}
 }).map(link=>link.url))];
}
