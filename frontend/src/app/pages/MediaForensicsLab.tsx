import { useState } from 'react';
import { Link } from 'react-router';
import { ArrowDownToLine, FileImage, FlaskConical, ScanSearch, ShieldAlert, Fingerprint, Layers, Upload, CheckCircle2 } from 'lucide-react';
import { Sidebar } from '../components/Sidebar';
import { analyzeMediaForensics, type MediaScenario, type MediaReport, type MediaImage, type MediaInput, type MediaDifference, type MediaRelation } from '../services/api';

const MAX_BYTES=6*1024*1024;
const scenarios: {id:MediaScenario; title:string; description:string}[]=[
  {id:'edited',title:'Changed wording',description:'Compare two fictional notices with different durations.'},
  {id:'recompressed',title:'JPEG recompression',description:'Inspect ordinary compression differences.'},
  {id:'identical',title:'Exact duplicate',description:'Confirm byte-for-byte identity.'},
];
const relations: Record<MediaRelation,{label:string;description:string;tone:string}>={
  identical_file:{label:'Identical file',description:'Both SHA-256 byte fingerprints match. This establishes identical submitted file bytes, not authenticity.',tone:'border-blue-200 bg-blue-50 text-blue-800'},
  identical_decoded_raster:{label:'Identical decoded raster',description:'The original file bytes differ, but the orientation-normalized RGBA rasters match.',tone:'border-blue-200 bg-blue-50 text-blue-800'},
  visual_similarity_candidate:{label:'Visual similarity candidate',description:'Coarse grayscale fingerprints are close. Inspect the differences and provenance before drawing a conclusion.',tone:'border-amber-200 bg-amber-50 text-amber-900'},
  no_near_match_signal:{label:'No near-match signal',description:'The heuristic did not establish a close match. Crops, rotations or low detail can prevent a match; this does not prove the images are unrelated.',tone:'border-slate-200 bg-slate-50 text-slate-700'},
};
const fmtBytes=(n:number)=>n>=1024*1024?`${(n/(1024*1024)).toFixed(2)} MiB`:`${(n/1024).toFixed(1)} KiB`;
const section='rounded-2xl border border-slate-200 bg-white p-5 sm:p-6';
const label='text-xs font-semibold uppercase tracking-wide text-slate-500';
const safeImage=(url:string)=>url.startsWith('data:image/png;base64,')?url:undefined;
const fileToInput=(file:File):Promise<MediaInput>=>new Promise((resolve,reject)=>{
  if(file.size===0||file.size>MAX_BYTES){reject(new Error('Each file must contain 1 byte to 6 MiB.'));return;}
  const reader=new FileReader();
  reader.onerror=()=>reject(new Error('Could not read the selected file.'));
  reader.onload=()=>{
    if(typeof reader.result!=='string'||!reader.result.includes(',')){reject(new Error('Invalid file reader result.'));return;}
    const mime=['image/jpeg','image/png','image/webp'].includes(file.type)?file.type as MediaInput['mime']:undefined;
    resolve({data:reader.result.split(',',2)[1],...(mime?{mime}:{})});
  };
  reader.readAsDataURL(file);
});
function download(url:string,name:string){
  const a=document.createElement('a');a.href=url;a.download=name;a.click();
}
function exportReport(report:MediaReport){
  // Fingerprints, measurements and metadata only; no embedded image pixels.
  const cleanImage=(image:MediaImage|null)=>image?{...image,preview:undefined,jpeg_residual:image.jpeg_residual?{...image.jpeg_residual,heatmap:undefined}:null}:null;
  const data={...report,image:cleanImage(report.image),reference:cleanImage(report.reference),
    comparison:report.comparison?{...report.comparison,difference:report.comparison.difference?{...report.comparison.difference,heatmap:undefined}:null}:null,
    export_scope:'Measurements and metadata only. Preview and map pixels omitted.'};
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  download(url,'originx-media-forensics.json');window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function FilePicker({title,file,onChange,disabled,optional=false}:{
  title:string;file:File|null;onChange:(f:File|null)=>void;disabled:boolean;optional?:boolean;
}){
  return <div className="min-w-0 rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4">
    <label className="flex items-start gap-3 cursor-pointer focus-within:ring-2 focus-within:ring-blue-500 rounded-lg">
      <span className="p-2 rounded-lg bg-blue-100 text-blue-700"><Upload size={19}/></span>
      <span className="min-w-0 flex-1"><span className="block text-sm font-semibold">{title}{optional?' (optional)':''}</span>
      <span className="block text-xs mt-1 text-slate-500 break-words">{file?`${file.name} · ${fmtBytes(file.size)}`:'Select JPEG, PNG or WebP'}</span>
      <input type="file" disabled={disabled} accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" aria-label={title} className="sr-only" onChange={e=>onChange(e.target.files?.[0]||null)}/></span>
    </label>
    {file&&<button type="button" disabled={disabled} onClick={()=>onChange(null)} className="mt-3 text-xs text-blue-700 font-medium">Remove selected file</button>}
  </div>;
}

function ImageFacts({image,title}:{image:MediaImage;title:string}){
  const info=[
    ['Format',image.format],['File size',fmtBytes(image.byte_count)],
    ['Stored dimensions',`${image.width} × ${image.height}`],
    ['Normalized dimensions',`${image.normalized_width} × ${image.normalized_height}`],
    ['EXIF',image.metadata.exif_present?'Present':'Not found'],['Capture time (unverified)',image.metadata.capture_time_as_written?.replace('T',' ')||'Not available'],
    ['EXIF orientation',image.metadata.orientation?.toString()||'Not available'],
    ['GPS tag',image.metadata.gps_tag_present?'Present · coordinates withheld':'Not found'],
    ['Software tag',image.metadata.software_tag_present?'Present':'Not found'],
    ['ICC profile',image.metadata.icc_profile_present?'Present':'Not found'],
  ];
  return <article className={section+' min-w-0'}>
    <h3 className="font-semibold text-sm flex gap-2 items-center"><FileImage size={17} className="text-blue-600"/>{title}</h3>
    <div className="mt-3 rounded-xl bg-slate-100 flex items-center justify-center min-h-36 overflow-hidden"><img className="w-full max-h-80 object-contain" src={safeImage(image.preview)} alt={title+' metadata-stripped preview'}/></div>
    <dl className="grid grid-cols-2 gap-3 mt-4">{info.map(([key,value])=><div key={key} className="min-w-0"><dt className="text-xs text-slate-500">{key}</dt><dd className="text-sm font-medium break-words mt-0.5">{value}</dd></div>)}</dl>
    <details className="mt-4 text-sm"><summary className="cursor-pointer font-semibold flex items-center gap-2"><Fingerprint size={16}/> File fingerprints</summary>
      {([['SHA-256 (original bytes)',image.sha256],['SHA-256 (normalized RGBA)',image.raster_sha256],['dHash (64-bit grayscale)',image.dhash64]]).map(([key,value])=><div className="mt-3" key={key}><p className="text-xs text-slate-500">{key}</p><code className="text-xs break-all block bg-slate-50 border border-slate-200 rounded p-2 mt-1 select-all">{value}</code></div>)}
    </details>
  </article>;
}

function DifferenceCard({data,title,description,filename}:{data:MediaDifference;title:string;description:string;filename:string}){
  return <article className={section+' min-w-0'}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{title}</h3><a href={safeImage(data.heatmap)} download={filename} className="text-xs font-medium text-blue-700 flex items-center gap-1"><ArrowDownToLine size={14}/> Save map</a></div>
    <p className="text-xs text-slate-500 mt-2">{description}</p>
    <img src={safeImage(data.heatmap)} alt={title+' — black means zero difference; brighter orange indicates larger difference'} className="mt-4 w-full max-h-72 object-contain bg-black rounded-xl"/>
    <div className="grid grid-cols-2 gap-2 mt-4"><div className="bg-slate-50 rounded-lg border border-slate-200 p-3"><p className="text-xs text-slate-500">Mean RGB difference (0–255)</p><p className="text-xl font-semibold tabular-nums">{data.mean_absolute_rgb_difference}</p></div>
    <div className="bg-slate-50 rounded-lg border border-slate-200 p-3"><p className="text-xs text-slate-500">Preview pixels ≥ {data.changed_pixel_threshold} difference</p><p className="text-xl font-semibold tabular-nums">{data.changed_pixel_percent}%</p></div></div>
    <p className="text-xs text-slate-500 mt-2">{data.width} × {data.height} preview · 4× brightness amplification · not a manipulation score</p>
  </article>;
}

function ComparisonPanel({report}:{report:MediaReport}){
  const [split,setSplit]=useState(50);
  const c=report.comparison;
  if(!c||!report.reference)return null;
  const r=relations[c.relation];
  return <section className={section+' space-y-5'}>
    <header className="flex flex-wrap justify-between gap-2 items-center"><h2 className="text-lg font-semibold flex items-center gap-2"><Layers size={19} className="text-blue-600"/> Visual Claim DNA</h2><span className={'border rounded-full px-3 py-1 text-xs font-semibold '+r.tone}>{r.label}</span></header>
    <p className="text-sm text-slate-600">{r.description}</p>
    <div className="grid sm:grid-cols-3 gap-3">{[
      ['Byte identity',report.image.sha256===report.reference.sha256?'Match':'Different'],
      ['dHash bit distance',`${c.dhash_distance} / ${c.dhash_bits}`],
      ['Aspect ratio',c.aspect_compatible?'Within 2%':'Different'],
    ].map(([key,value])=><div key={key} className="rounded-xl bg-slate-50 border border-slate-200 p-4"><p className="text-xs text-slate-500">{key}</p><p className="text-lg font-semibold mt-1">{value}</p></div>)}</div>
    <p className="text-xs text-slate-500">Heuristic candidate: distance ≤ {c.candidate_max_distance}, sufficient grayscale detail and compatible aspect ratios. {c.detail_sufficient?'Detail check passed.':'Detail check failed; near-match inference withheld.'}</p>
    {c.same_normalized_dimensions?<div>
      <div className="flex justify-between text-xs font-semibold text-slate-600 mb-2"><span>Reference</span><span>Investigated image</span></div>
      <div className="relative max-w-[720px] mx-auto overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
        <img src={safeImage(report.image.preview)} className="w-full block" alt="Investigated preview"/>
        <img src={safeImage(report.reference.preview)} className="absolute inset-0 w-full h-full object-fill" style={{clipPath:`inset(0 ${100-split}% 0 0)`}} alt="Reference preview overlaid"/>
        <div className="absolute top-0 bottom-0 w-0.5 bg-blue-600 pointer-events-none" style={{left:`${split}%`}}/>
      </div>
      <label className="block mt-3 text-xs font-medium text-slate-600">Drag to compare <input aria-label="Image comparison split" type="range" min={0} max={100} value={split} className="w-full accent-blue-600 mt-2" onChange={e=>setSplit(Number(e.target.value))}/></label>
    </div>:<p className="text-sm text-slate-500">Aligned split and difference map withheld: normalized dimensions differ.</p>}
  </section>;
}

export function MediaForensicsLab(){
  const [mode,setMode]=useState<'synthetic'|'submitted'>('synthetic');
  const [scenario,setScenario]=useState<MediaScenario>('edited');
  const [image,setImage]=useState<File|null>(null);
  const [reference,setReference]=useState<File|null>(null);
  const [authorized,setAuthorized]=useState(false);
  const [report,setReport]=useState<MediaReport>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const reset=()=>{setError('');setReport(undefined);};
  async function run(){
    setBusy(true);reset();
    try{
      if(mode==='synthetic')setReport(await analyzeMediaForensics({mode,scenario}));
      else{
        if(!image||!authorized)throw new Error('Choose an authorized image first.');
        const a=await fileToInput(image);
        const b=reference?await fileToInput(reference):undefined;
        setReport(await analyzeMediaForensics({mode,image:a,...(b?{reference:b}:{})}));
      }
    }catch(e){setError(e instanceof Error?e.message:'Image analysis failed.');}
    finally{setBusy(false);}
  }
  return <div className="min-h-screen bg-slate-50 text-slate-900">
    <Sidebar/>
    <main className="ml-64 max-w-[1540px] space-y-5">
      <header><p className="flex items-center gap-2 text-sm text-blue-600 font-medium"><ScanSearch size={20}/> OriginX Intelligence</p><h1 className="text-3xl font-bold mt-2">Media Forensics</h1><p className="text-slate-600 mt-2">Investigate image provenance clues, compare visual variants and document measurable differences.</p></header>
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 flex gap-3 items-start text-sm text-amber-900"><ShieldAlert className="shrink-0 mt-0.5" size={20}/><span>These measurements are review cues, not proof of manipulation, AI generation or authenticity. No reverse search or signed provenance validation is performed.</span></div>
      <section className={section+' space-y-4'}>
        <div className="grid sm:grid-cols-2 gap-2">
          {([['synthetic','Fictional demo',FlaskConical],['submitted','Analyze authorized images',FileImage]] as const).map(([id,title,Icon])=><button key={id} disabled={busy} aria-pressed={mode===id} onClick={()=>{setMode(id);reset();}} className={'flex items-center justify-center gap-2 rounded-xl border p-3 text-sm font-medium '+(mode===id?'border-blue-500 bg-blue-50 text-blue-700':'border-slate-200 text-slate-600')}><Icon size={17}/>{title}</button>)}
        </div>
        {mode==='synthetic'?<div className="grid md:grid-cols-3 gap-3">{scenarios.map(s=><button key={s.id} disabled={busy} aria-pressed={scenario===s.id} onClick={()=>{setScenario(s.id);reset();}} className={'rounded-xl border p-4 text-left '+(scenario===s.id?'border-blue-500 bg-blue-50/60':'border-slate-200')}><p className="font-semibold text-sm">{s.title}</p><p className="text-xs text-slate-500 mt-1">{s.description}</p></button>)}</div>:<>
          <div className="grid md:grid-cols-2 gap-3">
            <FilePicker key={'primary-'+(image?image.name:'none')} title="Investigated image" disabled={busy} file={image} onChange={f=>{setImage(f);setAuthorized(false);reset();}}/>
            <FilePicker key={'reference-'+(reference?reference.name:'none')} title="Reference image" disabled={busy} file={reference} onChange={f=>{setReference(f);setAuthorized(false);reset();}} optional/>
          </div>
          <p className="text-xs text-slate-500">Maximum 6 MiB and 12 megapixels per file; still JPEG/PNG/WebP only. Original bytes are sent to your OriginX backend for analysis, never to an external inference provider by this feature. No storage is performed by the endpoint.</p>
          <label className="flex gap-2 items-start text-sm"><input type="checkbox" className="accent-blue-600 mt-1" checked={authorized} onChange={e=>setAuthorized(e.target.checked)} disabled={busy}/>I am authorized to submit these images and understand that embedded timestamps are unverified.</label>
        </>}
        <div className="flex justify-end"><button disabled={busy||(mode==='submitted'&&(!image||!authorized))} onClick={()=>void run()} className="rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium px-5 py-3 disabled:opacity-50">{busy?'Analyzing image bytes…':mode==='synthetic'?'Run fictional comparison':'Analyze images'}</button></div>
        {error&&<p role="alert" className="text-sm text-rose-600 break-words">{error}</p>}
      </section>
      {report&&<>
        <section className={section+' flex flex-wrap gap-3 items-center justify-between'}>
          <div><p className={label}>{report.provenance==='synthetic'?'Fictional example':'User-submitted evidence'}</p>{report.demo_ground_truth&&<p className="mt-1 text-sm font-medium flex gap-2 items-start"><CheckCircle2 className="text-blue-600 shrink-0" size={17}/>{report.demo_ground_truth}</p>}<p className="text-xs mt-2 text-slate-500">Analyzed {new Date(report.analyzed_at).toLocaleString()} · No source verified</p></div>
          <button onClick={()=>exportReport(report)} className="px-3 py-2 flex gap-2 items-center rounded-lg border border-slate-300 text-sm font-medium"><ArrowDownToLine size={16}/> Export measurements</button>
        </section>
        <div className={'grid gap-4 '+(report.reference?'lg:grid-cols-2':'')}><ImageFacts image={report.image} title="Investigated image"/>{report.reference&&<ImageFacts image={report.reference} title="Submitted reference"/>}</div>
        {report.comparison&&<ComparisonPanel report={report}/>}
        {report.comparison?.difference&&<DifferenceCard data={report.comparison.difference} title="Aligned visual difference" description="Absolute RGB differences between the two orientation-normalized previews. Black is unchanged; brighter regions show stronger differences, including ordinary compression." filename="originx-pair-difference.png"/>}
        {(report.image.jpeg_residual||report.reference?.jpeg_residual)&&<div className="grid lg:grid-cols-2 gap-4">{report.image.jpeg_residual&&<DifferenceCard data={report.image.jpeg_residual} title="Investigated JPEG residual" description="Difference after re-encoding the investigated thumbnail at JPEG quality 90. A normal JPEG also produces residuals." filename="originx-image-residual.png"/>}{report.reference?.jpeg_residual&&<DifferenceCard data={report.reference.jpeg_residual} title="Reference JPEG residual" description="Difference after the same quality-90 re-encoding of the reference thumbnail." filename="originx-reference-residual.png"/>}</div>}
        <section className={section}><h2 className="font-semibold text-lg">Continue the investigation</h2><p className="text-sm mt-2 text-slate-600">Visual similarity cannot determine whether the text in an image is true. Verify the wording against independent evidence.</p><Link to="/verify" className="inline-block mt-3 text-sm font-medium text-blue-700">Open Verify Claim</Link></section>
        <details className={section}><summary className="cursor-pointer font-medium">Method and limitations</summary><ul className="mt-3 text-sm text-slate-600 space-y-2 list-disc pl-5">{report.limitations.map(v=><li key={v}>{v}</li>)}</ul></details>
      </>}
    </main>
  </div>;
}
