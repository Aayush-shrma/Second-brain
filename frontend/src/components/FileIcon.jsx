import React from 'react';

export default function FileIcon({ ext, className = "w-6 h-6" }) {
  const cleanExt = (ext || "").toLowerCase().replace(/^\./, '');

  let bgClass = "bg-slate-500/10 text-slate-400 border border-slate-500/20";
  let iconSvg = null;

  switch (cleanExt) {
    case 'pdf':
      bgClass = "bg-rose-500/10 text-rose-400 border border-rose-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z" />
          <polyline points="14 2 14 8 20 8" />
          <path d="M9 15h1a1.5 1.5 0 0 0 0-3h-1v5" />
          <path d="M12 12v5" />
          <path d="M15 12a2.5 2.5 0 0 1 0 5h-1v-5" />
        </svg>
      );
      break;
    case 'docx':
    case 'doc':
      bgClass = "bg-blue-500/10 text-blue-400 border border-blue-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="8" y1="13" x2="16" y2="13" />
          <line x1="8" y1="17" x2="14" y2="17" />
        </svg>
      );
      break;
    case 'pptx':
    case 'ppt':
      bgClass = "bg-orange-500/10 text-orange-400 border border-orange-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <rect x="3" y="3" width="18" height="12" rx="2" />
          <line x1="12" y1="15" x2="12" y2="21" />
          <line x1="9" y1="21" x2="15" y2="21" />
          <path d="m9 8 3-3 3 3" />
        </svg>
      );
      break;
    case 'xlsx':
    case 'xls':
    case 'csv':
      bgClass = "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <rect x="3" y="3" width="18" height="18" rx="2" />
          <line x1="3" y1="9" x2="21" y2="9" />
          <line x1="3" y1="15" x2="21" y2="15" />
          <line x1="9" y1="3" x2="9" y2="21" />
          <line x1="15" y1="3" x2="15" y2="21" />
        </svg>
      );
      break;
    case 'png':
    case 'jpg':
    case 'jpeg':
    case 'webp':
    case 'gif':
      bgClass = "bg-teal-500/10 text-teal-400 border border-teal-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <rect x="3" y="3" width="18" height="18" rx="2" />
          <circle cx="8.5" cy="8.5" r="1.5" />
          <path d="m21 15-5-5L5 21" />
        </svg>
      );
      break;
    case 'mp4':
    case 'mkv':
    case 'avi':
    case 'mov':
      bgClass = "bg-violet-500/10 text-violet-400 border border-violet-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <rect x="2" y="3" width="20" height="14" rx="2" />
          <polygon points="10 7 15 10 10 13 10 7" />
          <line x1="6" y1="21" x2="18" y2="21" />
          <line x1="12" y1="17" x2="12" y2="21" />
        </svg>
      );
      break;
    case 'mp3':
    case 'wav':
    case 'm4a':
      bgClass = "bg-amber-500/10 text-amber-400 border border-amber-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <path d="M12 2v20" />
          <path d="M17 5v14" />
          <path d="M22 9v6" />
          <path d="M7 5v14" />
          <path d="M2 9v6" />
        </svg>
      );
      break;
    case 'py':
    case 'js':
    case 'ts':
    case 'jsx':
    case 'tsx':
    case 'json':
    case 'yaml':
    case 'yml':
    case 'html':
    case 'css':
    case 'bat':
    case 'sh':
      bgClass = "bg-cyan-500/10 text-cyan-400 border border-cyan-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <polyline points="16 18 22 12 16 6" />
          <polyline points="8 6 2 12 8 18" />
          <line x1="12" y1="4" x2="12" y2="20" />
        </svg>
      );
      break;
    case 'md':
      bgClass = "bg-zinc-100/10 text-zinc-100 border border-zinc-100/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <line x1="4" y1="9" x2="20" y2="9" />
          <line x1="4" y1="15" x2="20" y2="15" />
          <line x1="10" y1="3" x2="8" y2="21" />
          <line x1="16" y1="3" x2="14" y2="21" />
        </svg>
      );
      break;
    case 'zip':
    case 'rar':
    case '7z':
    case 'tar':
    case 'gz':
      bgClass = "bg-gray-500/10 text-gray-400 border border-gray-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z" />
          <line x1="12" y1="11" x2="12" y2="17" />
          <line x1="10" y1="14" x2="14" y2="14" />
        </svg>
      );
      break;
    case 'web':
      bgClass = "bg-gradient-to-r from-violet-500/10 to-cyan-500/10 text-cyan-300 border border-cyan-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <circle cx="12" cy="12" r="10" />
          <line x1="2" y1="12" x2="22" y2="12" />
          <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
        </svg>
      );
      break;
    default:
      bgClass = "bg-slate-500/10 text-slate-400 border border-slate-500/20";
      iconSvg = (
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="12" y1="18" x2="12" y2="12" />
          <line x1="9" y1="15" x2="15" y2="15" />
        </svg>
      );
  }

  return (
    <div className={`p-2 rounded-xl flex items-center justify-center ${bgClass}`}>
      {iconSvg}
    </div>
  );
}
