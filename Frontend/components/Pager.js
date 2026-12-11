"use client";

import { Button } from "./ui";

export default function Pager({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil((total || 0) / (pageSize || 20)));
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <p className="text-slate-600">
        Page {page} of {pages} · {total || 0} records
      </p>
      <div className="flex gap-2">
        <Button type="button" tone="quiet" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Previous
        </Button>
        <Button type="button" tone="quiet" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
        </Button>
      </div>
    </div>
  );
}
