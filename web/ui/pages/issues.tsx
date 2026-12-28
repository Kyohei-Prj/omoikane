import { useState, type ChangeEvent, type ReactNode } from "react";
import { api, type Issue } from "../api.js";
import { ErrorNote, IssueStatusBadge, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";
import { CATEGORY_LABELS, SEVERITY_LABELS, SOURCE_KIND_LABELS, STATUS_LABELS } from "../states.js";

export function IssuesPage(): ReactNode {
  const issues = useFetch(() => api.listAllIssues(), 10000);
  const projects = useFetch(() => api.listProjects());
  const [filters, setFilters] = useState({ status: "", category: "", severity: "", source: "", query: "" });
  const projectName = (projectId: string) => projects.data?.find((p) => p.project.project_id === projectId)?.project.name ?? projectId;
  const filtered = (issues.data ?? []).filter((issue) => matchesFilters(issue, filters));
  return (
    <>
      <header className="page-head">
        <div>
          <h1>問題・改善事項</h1>
          <p className="subtitle">監査・検証・指摘から集約した問題の一覧</p>
        </div>
      </header>
      {issues.error !== null && <ErrorNote message={issues.error} />}
      <FilterBar filters={filters} onChange={setFilters} />
      {filtered.length === 0
        ? <div className="empty">該当する問題はありません。プロジェクト画面の「問題を取り出す」から監査所見を取り込めます。</div>
        : (
          <table className="data">
            <thead>
              <tr><th>タイトル</th><th>分類</th><th>重要度</th><th>状態</th><th>発見元</th><th>プロジェクト</th><th>更新</th></tr>
            </thead>
            <tbody>
              {filtered.map((issue) => (
                <tr key={`${issue.project_id}/${issue.issue_id}`}>
                  <td><a href={`#/projects/${encodeURIComponent(issue.project_id)}/issues/${encodeURIComponent(issue.issue_id)}`}>{issue.title}</a></td>
                  <td>{CATEGORY_LABELS[issue.category] ?? issue.category}</td>
                  <td>{SEVERITY_LABELS[issue.severity] ?? issue.severity}</td>
                  <td><IssueStatusBadge status={issue.status} /></td>
                  <td>{SOURCE_KIND_LABELS[issue.source.kind] ?? issue.source.kind}</td>
                  <td>{projectName(issue.project_id)}</td>
                  <td>{formatDateTime(issue.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </>
  );
}

interface Filters { status: string; category: string; severity: string; source: string; query: string }

function matchesFilters(issue: Issue, filters: Filters): boolean {
  if (filters.status !== "" && issue.status !== filters.status) return false;
  if (filters.category !== "" && issue.category !== filters.category) return false;
  if (filters.severity !== "" && issue.severity !== filters.severity) return false;
  if (filters.source !== "" && issue.source.kind !== filters.source) return false;
  const query = filters.query.trim();
  return query === "" || issue.title.includes(query) || issue.description.includes(query);
}

function FilterBar({ filters, onChange }: { filters: Filters; onChange: (next: Filters) => void }): ReactNode {
  const set = (key: keyof Filters) => (event: ChangeEvent<HTMLSelectElement | HTMLInputElement>) => onChange({ ...filters, [key]: event.target.value });
  return (
    <div className="filter-bar">
      <FilterSelect label="状態" value={filters.status} onChange={set("status")} options={Object.entries(STATUS_LABELS)} />
      <FilterSelect label="分類" value={filters.category} onChange={set("category")} options={Object.entries(CATEGORY_LABELS)} />
      <FilterSelect label="重要度" value={filters.severity} onChange={set("severity")} options={Object.entries(SEVERITY_LABELS)} />
      <FilterSelect label="発見元" value={filters.source} onChange={set("source")} options={Object.entries(SOURCE_KIND_LABELS)} />
      <input type="text" placeholder="検索" value={filters.query} onChange={set("query")} aria-label="問題を絞り込み" />
    </div>
  );
}

function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (event: ChangeEvent<HTMLSelectElement>) => void; options: [string, string][] }): ReactNode {
  return (
    <label className="filter-select">
      {label}
      <select value={value} onChange={onChange}>
        <option value="">すべて</option>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
    </label>
  );
}