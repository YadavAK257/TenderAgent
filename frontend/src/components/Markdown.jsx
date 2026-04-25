/**
 * Markdown.jsx — Renders markdown content with proper tables, headings, etc.
 * Replicates how Streamlit's st.markdown() renders LLM output.
 */
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

export default function Markdown({ children }) {
  if (!children) return null;

  return (
    <div className="md-content">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>
        {children}
      </ReactMarkdown>
    </div>
  );
}
