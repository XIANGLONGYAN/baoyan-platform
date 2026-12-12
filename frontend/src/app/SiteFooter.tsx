import { Link } from 'react-router';
import { areas } from './areas';

export function SiteFooter({ onOpenHelp }: { onOpenHelp: () => void }) {
  return <footer className="site-footer">
    <nav aria-label="页脚导航">
      <Link to="/">首页</Link>
      <Link to="/workspace">工作台</Link>
      {areas.map(area => <Link key={area.path} to={area.path}>{area.title}</Link>)}
      <button type="button" className="text-button" onClick={onOpenHelp}>使用说明</button>
    </nav>
    <p>©{new Date().getFullYear()}研路AI</p>
  </footer>;
}
