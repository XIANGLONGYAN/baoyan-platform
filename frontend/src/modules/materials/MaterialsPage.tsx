import { Loading } from '../../shared/Loading';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useSearchParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import * as api from './api';
import { MaterialsHome } from './MaterialsHome';
import { MaterialTemplates, useTemplateLibrary } from './templateLibrary';
import { MaterialWorkspace } from './MaterialWorkspace';
import './materials.css';
import './resume/resume.css';
import './ppt/ppt.css';
import './forms/forms.css';
import './hub.css';

export default function MaterialsPage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const location = useLocation();
  return <Workspace key={`${user?.id}:${location.pathname}:${params.toString()}`} />;
}
function Workspace() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const cache = useQueryClient();
  const library = useTemplateLibrary();
  const selected = params.get('document');
  const current = useQuery({ queryKey: ['materials', user?.id, 'document', selected], queryFn: () => api.material(selected!), enabled: !!selected });
  const opened = (record: api.Material) => {
    cache.setQueryData(['materials', user?.id, 'document', record.id], record);
    void cache.invalidateQueries({ queryKey: ['materials', user?.id, 'documents'] });
    void cache.invalidateQueries({ queryKey: ['applications'] });
    setParams({ document: record.id }, { replace: true });
  };
  const template = params.get('template');
  const readingTemplate = library.isPending && !!template && !['classic', 'modern', 'ppt-classic', 'ppt-modern'].includes(template);
  return <><Loading active={readingTemplate || !!selected && current.isPending} label={readingTemplate ? '正在读取模板…' : '正在读取材料…'} />{
    readingTemplate ? null : location.pathname === '/materials/templates' ? <MaterialTemplates /> : !selected ? <MaterialsHome /> : current.isPending ? null :
    current.isError || !current.data ? <div className="materials-page"><Link className="back-link" to="/materials">← 我的材料</Link><p role="alert">{api.materialError(current.error)}</p><button className="button button--secondary" onClick={() => void current.refetch()}>重新读取</button></div> :
    <MaterialWorkspace record={current.data} onConverted={opened} />
  }</>;

}
