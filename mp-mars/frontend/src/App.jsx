import { Routes, Route, Navigate } from "react-router-dom";
import Header from "./components/Header.jsx";
import CaseList from "./pages/CaseList.jsx";
import CaseView from "./pages/CaseView.jsx";

export default function App() {
  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <main className="flex-1 w-full max-w-7xl mx-auto px-6 py-8">
        <Routes>
          <Route path="/" element={<CaseList />} />
          <Route path="/cases/:caseId" element={<CaseView />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <footer className="border-t border-rule text-xs text-muted py-4 text-center">
        Every draft is a draft. An advocate must review and correct it before anything is filed. Not legal advice.
      </footer>
    </div>
  );
}
