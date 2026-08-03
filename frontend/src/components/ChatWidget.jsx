import { useState, useRef, useEffect, useCallback } from "react"
import DOMPurify from "dompurify"
import { authenticatedFetch } from "../lib/api"

const API = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/api\/?$/, "");

function renderMarkdown(text) {
 if (!text) return ''
 // Convert markdown to HTML, then sanitize with DOMPurify
 const html = text
 .replace(/&/g, '&amp;')
 .replace(/</g, '&lt;')
 .replace(/>/g, '&gt;')
 .replace(/"/g, '&quot;')
 .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
 .replace(/\*(.*?)\*/g, '<em>$1</em>')
 .replace(/^[-•]\s+(.+)/gm, '<li>$1</li>')
 .replace(/(<li>.*<\/li>)/gs, '<ul class="list-disc ml-4 my-1">$1</ul>')
 .replace(/\n/g, '<br/>')
 return DOMPurify.sanitize(html, { ALLOWED_TAGS: ['strong', 'em', 'br', 'ul', 'li'], ALLOWED_ATTR: ['class'] })
}

export default function ChatWidget() {
 const [open, setOpen] = useState(false)
 const [messages, setMessages] = useState(() => {
 try {
 const saved = sessionStorage.getItem("chat_messages")
 return saved ? JSON.parse(saved) : []
 } catch { return [] }
 })
 const [input, setInput] = useState("")
 const [loading, setLoading] = useState(false)
 const [listening, setListening] = useState(false)
 const messagesEndRef = useRef(null)

 // Draggable FAB state
 const [fabPos, setFabPos] = useState(() => {
 try {
 const saved = localStorage.getItem('chat_fab_pos')
 return saved ? JSON.parse(saved) : null
 } catch { return null }
 })
 const dragging = useRef(false)
 const dragOffset = useRef({ x: 0, y: 0 })
 const fabRef = useRef(null)

 const handleDragStart = useCallback((e) => {
 if (!fabRef.current) return
 const clientX = e.touches ? e.touches[0].clientX : e.clientX
 const clientY = e.touches ? e.touches[0].clientY : e.clientY
 const rect = fabRef.current.getBoundingClientRect()
 dragOffset.current = { x: clientX - rect.left, y: clientY - rect.top }
 dragging.current = true
 e.preventDefault()
 }, [])

 const handleDragMove = useCallback((e) => {
 if (!dragging.current) return
 const clientX = e.touches ? e.touches[0].clientX : e.clientX
 const clientY = e.touches ? e.touches[0].clientY : e.clientY
 const x = Math.max(0, Math.min(clientX - dragOffset.current.x, window.innerWidth - 48))
 const y = Math.max(0, Math.min(clientY - dragOffset.current.y, window.innerHeight - 48))
 setFabPos({ x, y })
 }, [])

 const handleDragEnd = useCallback(() => {
 if (!dragging.current) return
 dragging.current = false
 setFabPos(prev => {
 if (prev) {
 // Snap to nearest edge
 const snapped = { ...prev, x: prev.x < window.innerWidth / 2 ? 16 : window.innerWidth - 60 }
 localStorage.setItem('chat_fab_pos', JSON.stringify(snapped))
 return snapped
 }
 return prev
 })
 }, [])

 useEffect(() => {
 window.addEventListener('mousemove', handleDragMove)
 window.addEventListener('mouseup', handleDragEnd)
 window.addEventListener('touchmove', handleDragMove, { passive: false })
 window.addEventListener('touchend', handleDragEnd)
 return () => {
 window.removeEventListener('mousemove', handleDragMove)
 window.removeEventListener('mouseup', handleDragEnd)
 window.removeEventListener('touchmove', handleDragMove)
 window.removeEventListener('touchend', handleDragEnd)
 }
 }, [handleDragMove, handleDragEnd])

 useEffect(() => {
 messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
 }, [messages])

 // Persist chat history across page navigations
 useEffect(() => {
 if (messages.length > 0) {
 sessionStorage.setItem("chat_messages", JSON.stringify(messages.slice(-50)))
 }
 }, [messages])

 const send = async (text) => {
 const userMsg = (text || input).trim()
 if (!userMsg || loading) return
 setMessages(m => [...m, { role: "user", text: userMsg }])
 setInput("")
 setLoading(true)
 try {
 const token = localStorage.getItem("token") || ""
 const guestId = localStorage.getItem("guestId") || ""
 const controller = new AbortController()
 const timeout = setTimeout(() => controller.abort(), 30000) // 30s timeout
 const res = await authenticatedFetch(`${API}/api/analysis/chat`, {
 method: "POST",
 headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, "X-Guest-ID": guestId },
 body: JSON.stringify({ message: userMsg }),
 signal: controller.signal,
 })
 clearTimeout(timeout)
 if (!res.ok) {
 const errText = await res.text().catch(() => "Server error")
 throw new Error(`API error (${res.status}): ${errText.slice(0, 100)}`)
 }
 const data = await res.json()
 const context = Array.isArray(data.context_used) ? data.context_used : []
 const contextLabel = context.length > 0 ? `📊 ${context.join(', ')}` : ''
 setMessages(m => [...m, { role: "ai", text: data.reply || "I couldn't process that. Try rephrasing.", context: contextLabel }])
 } catch (err) {
 const msg = err.name === 'AbortError' ? "Request timed out. Please try again." : "Connection error. Please try again."
 setMessages(m => [...m, { role: "ai", text: msg }])
 } finally { setLoading(false) }
 }

 const startVoice = () => {
 if (!('webkitSpeechRecognition' in window || 'SpeechRecognition' in window)) {
 alert("Voice input is not supported in this browser.")
 return
 }
 const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
 const recognition = new SpeechRecognition()
 recognition.lang = 'en-IN'
 setListening(true)
 recognition.onresult = (event) => {
 try {
 const transcript = event?.results?.[0]?.[0]?.transcript
 if (transcript) setInput(transcript)
 } catch { /* ignore malformed results */ }
 setListening(false)
 }
 recognition.onerror = () => setListening(false)
 recognition.onend = () => setListening(false)
 try { recognition.start() } catch { setListening(false) }
 }

 // Escape key to close
 useEffect(() => {
 if (!open) return
 const handler = (e) => { if (e.key === 'Escape') setOpen(false) }
 window.addEventListener('keydown', handler)
 return () => window.removeEventListener('keydown', handler)
 }, [open])

 return (
 <>
 <button
 ref={fabRef}
 onClick={() => { if (!dragging.current) setOpen(!open) }}
 onMouseDown={handleDragStart}
 onTouchStart={handleDragStart}
 className="w-12 h-12 bg-indigo-600 text-white rounded-full shadow-lg hover:bg-indigo-700 flex items-center justify-center text-xl z-50 cursor-grab active:cursor-grabbing select-none"
 style={{
 position: 'fixed',
 ...(fabPos ? { left: fabPos.x, top: fabPos.y } : { right: 16, bottom: 24 }),
 touchAction: 'none',
 }}
 aria-label={open ? "Close AI chat assistant" : "Open AI chat assistant"}>
 {open ? "✕" : "💬"}
 </button>
 {open && (
 <div role="dialog" aria-label="AI Research Assistant Chat" className="fixed bottom-4 right-3 md:right-6 w-[calc(100vw-1.5rem)] max-w-96 rounded-lg shadow-2xl border border-gray-200 z-50 flex flex-col bg-white" style={{height: "min(26rem, calc(100dvh - 5rem))"}}>
 <div className="p-3 bg-indigo-600 text-white rounded-t-lg font-semibold text-sm md:text-base flex items-center justify-between">
 <span>🤖 AI Research Assistant</span>
 <button onClick={() => setOpen(false)} className="w-7 h-7 rounded-full hover:bg-white/20 flex items-center justify-center text-lg transition-colors" aria-label="Close chat">✕</button>
 </div>
 <div className="flex-1 overflow-y-auto p-3 space-y-2">
 {messages.length === 0 && (
 <div className="text-sm text-gray-500">
 <p className="font-semibold text-sm" style={{ color: 'var(--text-primary, #111)' }}>💡 Ask me anything</p>
 <p className="mt-1 text-xs leading-relaxed">I can help you get started investing, review your portfolio, or explain mutual fund concepts.</p>
 <div className="mt-2 space-y-1">
 {[
  "I earn ₹80K/month. Help me start investing.",
  "I have ₹5L sitting idle in my savings. Where to park it?",
  "Help me build a 6-month emergency fund",
  "I want to save for my child's education in 15 years",
  "What's the best way to save tax with mutual funds?",
  "How does my portfolio look?",
  "Am I diversified enough?",
  "Which of my funds should I worry about?",
 ].map(q => (
 <button key={q} onClick={() => send(q)} className="block text-indigo-500 hover:underline text-left text-xs">{q}</button>
 ))}
 </div>
 </div>
 )}
 {messages.map((m, i) => (
 <div key={i} className={`p-2 rounded-lg text-sm ${m.role === "user" ? "ml-8" : "mr-8"}`} style={m.role === "user" ? { backgroundColor: 'rgba(99,102,241,0.12)', color: 'var(--text-primary)' } : { backgroundColor: 'var(--card-bg-hover)', color: 'var(--text-primary)' }}>
 {m.role === "ai"
 ? <div dangerouslySetInnerHTML={{ __html: renderMarkdown(m.text) }} />
 : m.text}
 {m.context && <div className="text-xs mt-1 opacity-50">{m.context}</div>}
 </div>
 ))}
 {loading && <div className="text-sm text-gray-400 animate-pulse">Analyzing...</div>}
 <div ref={messagesEndRef} />
 </div>
 <div className="p-2 border-t border-gray-200 flex gap-2">
 <input type="text" value={input} onChange={e => setInput(e.target.value)}
 onKeyDown={e => e.key === "Enter" && !e.shiftKey && send()}
 placeholder="Ask about funds..." aria-label="Type your question"
 autoComplete="off"
 className="flex-1 p-2 border border-gray-300 rounded text-sm bg-white text-gray-900 placeholder-gray-400 dark:placeholder-gray-500" />
 <button onClick={startVoice} className={`px-2 ${listening ? 'text-red-500 animate-pulse' : 'text-gray-400 hover:text-indigo-500'}`}
 aria-label={listening ? "Listening for voice input" : "Start voice input"}>🎤</button>
 <button onClick={() => send()} disabled={loading || !input.trim()} aria-label="Send message"
 className="bg-indigo-600 text-white px-3 rounded hover:bg-indigo-700 disabled:opacity-50">→</button>
 </div>
 <p className="text-[10px] text-gray-400 p-1 text-center">⚠️ AI-generated analysis · Not financial advice · Consult SEBI-registered advisor</p>
 </div>
 )}
 </>
 )
}
