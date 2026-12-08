import { Link } from "react-router-dom";
import BrandMark from "../components/BrandMark";

export default function NotFoundPage() {
  return (
    <div className="grid min-h-[100dvh] place-items-center bg-[#080b10] px-6 text-center text-white">
      <div>
        <div className="mb-10 flex justify-center">
          <BrandMark compact />
        </div>
        <p className="font-mono text-sm text-blue-300/80">404</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">This page doesn&apos;t exist</h1>
        <p className="mt-3 text-sm text-gray-400">The link may be old or mistyped.</p>
        <Link to="/" className="mt-8 inline-block rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold hover:bg-blue-500">
          Back to home
        </Link>
      </div>
    </div>
  );
}
