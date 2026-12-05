import type { ReactNode } from 'react';
import {useSearchParams} from 'react-router';
import LegacyExperienceSearch from './LegacyExperienceSearch';
import WorkflowSearch from './WorkflowSearch';
export default function ExperienceSearch({ history }: { history?: ReactNode }){
 const [params]=useSearchParams();
 return params.has('session')||params.get('scope')==='private'?<LegacyExperienceSearch history={history}/>:<WorkflowSearch history={history}/>;
}
