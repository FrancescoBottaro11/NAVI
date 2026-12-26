import Link from "next/link";
export default function NotFound() { return <div className="py-16"><h1 className="text-3xl font-semibold">This page does not exist</h1><p className="mt-2"><Link className="link" href="/fleet">Go to the fleet</Link></p></div>; }
