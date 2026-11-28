import {useSearchParams} from 'react-router';
import LegacyExperienceSearch from './LegacyExperienceSearch';
import WorkflowSearch from './WorkflowSearch';
export default function ExperienceSearch(){
 const [params]=useSearchParams();
 return params.has('session')||params.get('scope')==='private'?<LegacyExperienceSearch/>:<WorkflowSearch/>;
}
