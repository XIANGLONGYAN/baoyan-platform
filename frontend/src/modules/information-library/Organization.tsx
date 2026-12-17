import { FolderPlus, Folder, Bookmark, Inbox, Link2 } from 'lucide-react';
import { Dialog } from '../../shared/Dialog';
import ReaderGuide from '../../shared/ReaderGuide';
import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { request } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import { useZhihuReader } from '../information-search/ZhihuLogin';
import * as api from './api';
import { queueArticle, resumeArticle, stopArticle, useReaderState, useReaderStatus } from './articleReader';

type Folder = { id: string; name: string };
export const sourceNames = {
  xhs: '小红书',
  notice: '官方通知',
  wechat: '微信',
  zhihu: '知乎',
  official: '院校官网',
  message: '工作台消息',
};
const base = '/information-library';
const linkTitleLimit = 500;
const send = <T,>(path: string, body: unknown, method = 'POST') =>
  request<T>(base + path, { method, body: JSON.stringify(body) });
export function useFolders() {
  return useQuery({
    queryKey: [...api.key, 'folders'],
    queryFn: () => request<Folder[]>(base + '/folders'),
  });
}

export function LinkBookmark({
  url,
  title = '',
  excerpt = '',
  folder = '',
  onOpenSaved,
  onSaved,
}: {
  url?: string;
  title?: string;
  excerpt?: string;
  folder?: string;
  onOpenSaved?: () => void;
  onSaved?: () => void;
}) {
  const [value, setValue] = useState(''),
    [caption, setCaption] = useState(''),
    [body, setBody] = useState('');
  const address = url || value.trim();
  const [destination, setDestination] = useState(folder);
  const folders = useFolders();
  const cache = useQueryClient();
  const saved = useQuery({
    queryKey: [...api.key, 'link', address],
    enabled: !!url,
    queryFn: () =>
      request<api.Entry | null>(
        base + '/saved-link?' + new URLSearchParams({ url: address }),
      ),
  });
  const capture = useMutation({
    mutationFn: () =>
      send<api.Item>('/links', {
        url: address,
        // Match the API's Unicode character count, including supplementary characters.
        title: Array.from(title || caption).slice(0, linkTitleLimit).join(''),
        text: body,
        excerpt: excerpt.slice(0, 2000),
        folder_id: destination === 'unfiled' ? null : destination || (folders.data?.length ? null : undefined),
      }),
    onError: () => { void cache.invalidateQueries({queryKey: api.key}); },
    onSuccess: (entry) => {
      queueArticle(entry);
      cache.setQueryData([...api.key, 'link', address], entry);
      onSaved?.();
      void cache.invalidateQueries({ queryKey: api.key });
    },
  });
  const current = saved.data?.active ? saved.data : !url ? capture.data : null;
  const reading = useReaderStatus(current?.id || '');
  if (current)
    return (
      <span>
        <Link onClick={onOpenSaved} to={'/research/library?item=' + current.id}>查看已收藏资料</Link>
        {capture.isError && <span role="alert">{api.message(capture.error)}</span>}
        {reading && <span role="status">{reading}</span>}
        {!url && (
          <button
            type="button"
            onClick={() => {
              capture.reset();
              setValue('');
              setCaption('');
              setBody('');
            }}
          >
            继续添加
          </button>
        )}
      </span>
    );
  return (
    <div>
      {!url && (
        <>
          <label>
            原文链接
            <input
              type="url"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder="微信、知乎或小红书链接"
            />
          </label>
          <label>
            标题（可选）
            <input
              maxLength={linkTitleLimit}
              value={caption}
              onChange={(e) => setCaption(e.target.value)}
            />
          </label>
          <label>
            可取得的原文（可后补）
            <textarea
              maxLength={40000}
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
        </>
      )}
      {!!folders.data?.length && (
        <label>
          收藏至
          <select
            value={destination === 'unfiled' ? '' : destination}
            onChange={(e) => setDestination(e.target.value)}
          >
            <option value="">未归档</option>
            {folders.data.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <button
        type="button"
        className={url ? "text-link" : "button button--primary"}
        disabled={!address || capture.isPending}
        onClick={() => capture.mutate()}
      >
        {url ? '收藏' : '保存链接'}
      </button>
      {capture.isError && <p role="alert">{api.message(capture.error)}</p>}
    </div>
  );
}

export function CompleteBody({
  entry,
  onComplete,
}: {
  entry: api.Item;
  onComplete: (updated: api.Item) => void;
}) {
  const [text, setText] = useState('');
  const progress = useReaderState(entry.id);
  const {user} = useAuth();
  const canReadZhihu = entry.active && entry.kind === 'zhihu' && !entry.snapshot.text &&
    /^https:\/\/(?:(?:www\.)?zhihu\.com\/question\/\d+\/answer\/\d+|zhuanlan\.zhihu\.com\/p\/\d+)\/?(?:[?#]|$)/.test(entry.url);
  const paired = useZhihuReader(user?.id ?? '', !!user && canReadZhihu);
  const reading = progress?.message ?? '';
  useEffect(() => { queueArticle(entry); }, [entry.id, entry.revision]);
  const cache = useQueryClient();
  const save = useMutation({
    mutationFn: () =>
      send<api.Item>(
        '/items/' + entry.id + '/body',
        { text, expected_revision: entry.revision },
        'PATCH',
      ),
    onSuccess: (updated) => {
      onComplete(updated);
      return cache.invalidateQueries({ queryKey: api.key });
    },
  });
  return (
    <div>
      {reading && <p role="status">{reading}</p>}
      {canReadZhihu && paired && !progress?.action &&
        <button type="button" disabled={save.isPending || !!text.trim()}
          onClick={() => queueArticle(entry, true)}>用本机补读</button>}
      {progress?.action === 'confirm' &&
        <button type="button" onClick={() => resumeArticle(entry.id)}>已在官方页面确认可读，继续补读</button>}
      {(progress?.action === 'confirm' || progress?.action === 'verify') &&
        <button type="button" onClick={() => stopArticle(entry.id)}>停止本次补读</button>}
      {entry.active && (progress?.action === 'retry' || progress?.action === 'pair') &&
        <button type="button" disabled={save.isPending || !!text.trim()}
          onClick={() => queueArticle(entry, true)}>重新补读</button>}
      {progress?.action === 'pair' && <ReaderGuide/>}
      <label>
        补充来源正文
        <textarea
          maxLength={40000}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <button
        type="button"
        disabled={!text.trim() || save.isPending}
        onClick={() => save.mutate()}
      >
        保存正文
      </button>
      {save.isError && <p role="alert">{api.message(save.error)}</p>}
    </div>
  );
}

function CreateFolderForm({ onCreated }: { onCreated: (id: string, name:string) => void }) {
  const [name, setName] = useState('');
  const cache = useQueryClient();
  const add = useMutation({
    mutationFn: (value: string) => send<Folder>('/folders', { name: value }),
    onSuccess: () => { void cache.invalidateQueries({ queryKey: api.key }); },
  });
  return (
    <form onSubmit={event => {
      event.preventDefault();
      if (!name.trim() || add.isPending) return;
      // Per-call callbacks only run while this form is still mounted.
      add.mutate(name, { onSuccess: folder => onCreated(folder.id, folder.name) });
    }}>
      <label>文件夹名称
        <input value={name} maxLength={80} onChange={event => setName(event.target.value)} />
      </label>
      {add.isError && <p role="alert">{api.message(add.error)}</p>}
      <button className="button button--primary" disabled={!name.trim() || add.isPending}>创建文件夹</button>
    </form>
  );
}

type LibraryAction = "link" | "folder" | null;

export function FolderTools({
  action,
  setAction,
  folder,
  choose,
  dropProps,
}: {
  folder: string;
  action: LibraryAction;
  setAction: (value: LibraryAction) => void;
  choose: (id: string) => void;
  dropProps: (id:string) => React.HTMLAttributes<HTMLButtonElement>;
}) {
  const formRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (action) formRef.current?.querySelector('input')?.focus();
  }, [action]);
  const folders = useFolders();
  const notes = useQuery({
    queryKey: [...api.key, 'folder-notes', folder],
    enabled: !!folder && folder !== 'unfiled',
    queryFn: () =>
      request<api.Summary[]>(base + '/folders/' + folder + '/notes'),
  });
  return (
    <section>
      <div className="library-tools">
        <nav className="favorites-folders" aria-label="收藏文件夹">
          <button type="button" aria-current={!folder ? 'page' : undefined} onClick={()=>choose('')}><Bookmark size={18} aria-hidden="true" />全部收藏</button>
          <button {...dropProps('unfiled')} type="button" aria-current={folder === 'unfiled' ? 'page' : undefined} onClick={()=>choose('unfiled')}><Inbox size={18} aria-hidden="true" />未归档</button>
          {folders.data?.map(f=><button {...dropProps(f.id)} key={f.id} type="button" aria-current={folder === f.id ? 'page' : undefined} onClick={()=>choose(f.id)}><Folder size={18} aria-hidden="true" /><span>{f.name}</span></button>)}
        </nav>
        <button type="button" className="button" onClick={() => setAction('folder')}>
          <FolderPlus size={18} aria-hidden="true" />新建文件夹
        </button>
        <button type="button" className="button button--primary library-link-action" onClick={() => setAction('link')}>
          <Link2 size={18} aria-hidden="true" />粘贴链接
        </button>
      </div>
      <Dialog open={action !== null} title={action === 'folder' ? '新建文件夹' : '粘贴链接添加资料'}
        className="library-action-dialog" onClose={() => setAction(null)}>
        <div ref={formRef}>
          {action === 'folder' ? (
            <CreateFolderForm key={folder} onCreated={id => {
              setAction(null);
              choose(id);
            }} />
          ) : action === 'link' && <LinkBookmark key={folder} folder={folder} onOpenSaved={() => setAction(null)} />}
        </div>
      </Dialog>
      {notes.data?.map((note) => (
        <p key={note.id}>
          <Link to={'?folder=' + folder + '&summary=' + note.id}>
            文件夹笔记 · {note.title}
          </Link>
        </p>
      ))}
      {(folders.isError || notes.isError) && (
        <p role="alert">
          {api.message(notes.error || folders.error)}
        </p>
      )}
    </section>
  );
}

export function SaveFolderNote({ id }: { id: string }) {
  const [params] = useSearchParams();
  const [chosen, setChosen] = useState('');
  const folder =
    chosen ||
    (params.get('folder') === 'unfiled' ? '' : params.get('folder')) ||
    '';
  const folders = useFolders(),
    cache = useQueryClient();
  const save = useMutation({
    mutationFn: () => send<void>('/folders/' + folder + '/notes/' + id, {}),
    onSuccess: () =>
      cache.invalidateQueries({ queryKey: [...api.key, 'folder-notes'] }),
  });
  return (
    <div>
      <label>
        笔记文件夹
        <select
          value={folder}
          onChange={(e) => {
            setChosen(e.target.value);
            save.reset();
          }}
        >
          <option value="">请选择</option>
          {folders.data?.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={!folder || save.isPending}
        onClick={() => save.mutate()}
      >
        保存为文件夹笔记
      </button>
      {save.isSuccess && <span>已保存</span>}
      {save.isError && <p role="alert">{api.message(save.error)}</p>}
    </div>
  );
}

export function MessageBookmark({ id }: { id: string }) {
  const cache = useQueryClient();
  const key = [...api.key, 'message-bookmark', id];
  const saved = useQuery({
    queryKey: key,
    queryFn: () => request<api.Entry | null>(base + '/saved?key=message:' + id),
  });
  const save = useMutation({
    mutationFn: () => send<api.Item>('/message-bookmarks/' + id, {}),
    onSuccess: (entry) => {
      cache.setQueryData(key, entry);
      void cache.invalidateQueries({ queryKey: api.key });
    },
  });
  if (saved.data?.active)
    return (
      <Link to={'/research/library?item=' + saved.data.id}>查看已收藏资料</Link>
    );
  return (
    <>
      <button
        type="button"
        disabled={save.isPending}
        className="text-link"
        onClick={() => save.mutate()}
      >
        收藏消息链接
      </button>
      {save.isError && <p role="alert">{api.message(save.error)}</p>}
    </>
  );
}


export function useFiling(owner:string|null, done: (ids: string[]) => void) {
  const cache = useQueryClient();
  const folders = useFolders();
  const [items, setItems] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [hover, setHover] = useState('');
  const dragging = useRef<string[]>([]);
  const [notice, setNotice] = useState('');
  const move = useMutation({
    mutationFn: ({ids, target}: {ids:string[]; target:string; name:string}) =>
      send<void>('/move', {ids, folder_id:target === 'unfiled' ? null : target}),
    onSuccess: (_, {ids, name}) => {
      setItems([]);
      setNotice('已将 ' + ids.length + ' 条收藏移至「' + name + '」');
      done(ids);
      void cache.invalidateQueries({queryKey:api.key});
    },
  });
  useEffect(() => {
    setItems([]);
    setNotice('');
    dragging.current=[];
    setHover('');
    move.reset();
  }, [owner, move.reset]);
  function submit(ids:string[], target:string, name?:string) {
    if (!ids.length || move.isPending) return;
    setNotice('');
    move.mutate({ids, target, name:name ?? folders.data?.find(f=>f.id===target)?.name ?? '未归档'});
  }
  function end() { dragging.current=[]; setHover(''); }
  return {
    open(ids:string[]) {
      if (move.isPending) return;
      setNotice('');
      move.reset();
      setCreating(false);
      setItems(ids);
    },
    drag(ids:string[]) {
      return {
        draggable:!move.isPending,
        onDragStart(e:React.DragEvent) {
          dragging.current=ids;
          e.dataTransfer.effectAllowed='move';
          e.dataTransfer.setData('application/x-workbench-favorites','move');
        },
        onDragEnd:end,
      };
    },
    dropProps(target:string) {
      return {
        className:hover===target?'folder-drop':'',
        onDragOver(e:React.DragEvent) {
          if (!dragging.current.length) return;
          e.preventDefault();
          e.dataTransfer.dropEffect='move';
          setHover(target);
        },
        onDragLeave(){setHover('');},
        onDrop(e:React.DragEvent) {
          e.preventDefault();
          submit(dragging.current,target);
          end();
        },
      };
    },
    feedback:<>
      {notice && <p role="status">{notice}</p>}
      {!items.length && move.isPending && <p role="status">正在移动…</p>}
      {!items.length && move.isError && <p role="alert">{api.message(move.error)}</p>}
      <Dialog open={!!items.length} title={'移动 ' + items.length + ' 条收藏到'} onClose={()=>{if (!move.isPending) setItems([]);}}>
        {creating ? <CreateFolderForm onCreated={(id,name)=>{setCreating(false);submit(items,id,name);}}/> :
          <div className="favorites-folders">
            {folders.data?.map(f=><button key={f.id} type="button" disabled={move.isPending} onClick={()=>submit(items,f.id,f.name)}><Folder size={18}/>{f.name}</button>)}
            <button type="button" disabled={move.isPending} onClick={()=>submit(items,'unfiled')}><Inbox size={18}/>未归档</button>
            <button type="button" disabled={move.isPending} onClick={()=>setCreating(true)}><FolderPlus size={18}/>新建文件夹并移入</button>
          </div>}
        {move.isError && <p role="alert">{api.message(move.error)}</p>}
        {folders.isError && <p role="alert">{api.message(folders.error)}</p>}
      </Dialog>
    </>,
  };
}
