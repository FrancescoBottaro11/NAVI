import Link from "next/link";
import { Empty, PageHeader } from "@/components/Primitives";

export default function NotFound() {
  return <><PageHeader title="This page does not exist" /><Empty icon="unknown" title="The address may be old or mistyped"><Link className="link" href="/fleet">Go to the fleet</Link> or <Link className="link" href="/">open the chat</Link>.</Empty></>;
}
