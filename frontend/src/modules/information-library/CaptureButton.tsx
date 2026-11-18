import { Link } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Bookmark } from 'lucide-react';
import * as api from './api';

export default function CaptureButton({ source }: { source: api.Capture }) {
  const saved = api.useSaved(source);
  const cache = useQueryClient();
  const mutation = useMutation({
    mutationFn: () =>
      saved.data?.active
        ? api.edit(saved.data, { active: false })
        : api.capture(source),
    onSuccess: (entry) => {
      cache.setQueryData(api.savedKey(source), entry);
      void cache.invalidateQueries({ queryKey: api.key });
    },
  });
  return (
    <div className="information-save">
      <button
        type="button"
        className="button button--secondary"
        disabled={saved.isPending || mutation.isPending || saved.isError}
        aria-pressed={saved.data?.active || false}
        onClick={() => mutation.mutate()}
      >
        <Bookmark
          size={16}
          aria-hidden="true"
          fill={saved.data?.active ? 'currentColor' : 'none'}
        />
        {mutation.isPending
          ? '正在保存…'
          : saved.data?.active
            ? '取消收藏'
            : '收藏到信息库'}
      </button>
      {saved.isError && (
        <button
          type="button"
          className="text-link"
          onClick={() => saved.refetch()}
        >
          重试查询收藏
        </button>
      )}
      {saved.data?.active && (
        <Link to={`/research/library?item=${saved.data.id}`}>
          标签与私人笔记
        </Link>
      )}
      {mutation.isError && <p role="alert">{api.message(mutation.error)}</p>}
      {mutation.isSuccess && !saved.data?.active && (
        <span role="status">已取消，原资料与笔记保留</span>
      )}
    </div>
  );
}
