import type { ReactNode } from "react";
import { EmptyNote } from "../components.js";

export function NotFoundPage(): ReactNode {
  return <EmptyNote>ページが見つかりません。<a href="#/">ホームに戻る</a></EmptyNote>;
}