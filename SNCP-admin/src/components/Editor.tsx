// 宽屏保留列表上下文，窄屏使用原生对话框管理焦点。
import { AnimatePresence, motion } from 'motion/react';
import { X } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { Dialog } from './ui';

const compact = window.matchMedia('(max-width: 1000px)');

export default function Editor({ title, children, onClose, item }: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  item: string | number | null;
}) {
  const [mobile, setMobile] = useState(compact.matches);
  useEffect(() => {
    const update = () => setMobile(compact.matches);
    compact.addEventListener('change', update);
    return () => compact.removeEventListener('change', update);
  }, []);
  if (mobile) return <Dialog open={item !== null} title={title} onClose={onClose} wide>{children}</Dialog>;
  return (
    <AnimatePresence mode="popLayout">
      {item !== null && <motion.aside key={item} className="editor" aria-label={title}
        initial={{ opacity: 0, x: 22 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 14 }}
        transition={{ duration: .23, ease: [.2, .8, .22, 1] }}
        onKeyDown={event => { if (event.key === 'Escape') onClose(); }}>
        <div className="dialog-heading">
          <h3>{title}</h3>
          <button className="dialog-close" type="button" aria-label="关闭编辑" onClick={onClose}><X size={18} /></button>
        </div>
        {children}
      </motion.aside>}
    </AnimatePresence>
  );
}
