import React, { lazy, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router';
import '../../src/app/styles.css';
import { PageHead } from '../../src/shared/PageHead';
import { Card } from '../../src/shared/Card';
import { Menu } from '../../src/shared/Menu';
import { LoadingBoundary } from '../../src/shared/LoadingBoundary';
import { MotionProvider } from '../../src/shared/MotionProvider';
import { Skeleton } from '../../src/shared/Skeleton';
import { EmptyState } from '../../src/shared/EmptyState';
import { ErrorState } from '../../src/shared/ErrorState';

function Demo() {
  const [result, setResult] = useState('未选择');
  const [Child, setChild] = useState<React.ComponentType | null>(null);
  function load(delay: number) {
    setChild(lazy(() => new Promise(resolve => setTimeout(() => resolve({ default: () => <p>加载完成</p> }), delay))));
  }
  return <main className="main-content">
    <PageHead title="底座组件验收" description="仅用于合成测试" actions={<button onClick={() => load(550)}>慢加载</button>} />
    <button onClick={() => load(100)}>快加载</button>
    <Card><div style={{ overflow: 'hidden', height: 48 }}>
      <Menu label="操作菜单" items={[
        { id: 'first', label: '第一个操作', onSelect: () => setResult('第一个操作') },
        { id: 'disabled', label: '禁用操作', disabled: true },
        { id: 'last', label: '最后一个操作', onSelect: () => setResult('最后一个操作') },
      ]} />
    </div><p>{result}</p><label htmlFor="native">原生选择</label>
      <select id="native"><option value="one">选项一</option><option value="two">选项二</option></select>
      <Skeleton height="2rem" />
    </Card>
    <div data-testid="long-content"><PageHead title={'超长材料名称'.repeat(20)} description={'补充说明'.repeat(40)} />
      <p>999999999999999999999999999999999999999999999999999999999999</p></div>
    <EmptyState title="尚无材料" description="可以新建第一份材料。" action={<button>新建材料</button>} />
    <ErrorState title="读取失败" description="服务暂时不可用，请重新读取。" action={<button>重新读取</button>} />
    <LoadingBoundary>{Child && <Child />}</LoadingBoundary>
  </main>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><MotionProvider><MemoryRouter><Demo /></MemoryRouter></MotionProvider></React.StrictMode>);
