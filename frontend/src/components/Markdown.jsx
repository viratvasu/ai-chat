import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

export default function Markdown({ children }) {
  if (!children) return null
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node, ...props }) => <a target="_blank" rel="noreferrer" {...props} />,
          code({ inline, className, children, ...props }) {
            if (inline) return <code className="md-code-inline" {...props}>{children}</code>
            return (
              <pre className="md-pre"><code className={className} {...props}>{children}</code></pre>
            )
          },
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}
