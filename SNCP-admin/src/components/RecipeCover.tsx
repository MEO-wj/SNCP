import { Soup } from 'lucide-react';
import { useState } from 'react';
import { apiUrl } from '../api/client';

export default function RecipeCover({ url }: { url?: string | null }) {
  const [broken, setBroken] = useState('');
  const src = url?.startsWith('/static/') ? apiUrl(url) : url;
  return src && broken !== src
    ? <img className="cover-thumb" src={src} alt="" loading="lazy" onError={() => setBroken(src)} />
    : <span className="cover-placeholder"><Soup /></span>;
}
