import { useState, useEffect } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { motion, AnimatePresence } from "framer-motion"
import { Phone, Mail, ArrowRight, ShieldCheck, RefreshCw } from "lucide-react"
import { Button } from "../components/ui/Button"
import { useSteps } from "../store/StepContext"
import { useAuth } from "../contexts/AuthContext"
import { toast } from "sonner"
import { apiUrl } from "../lib/api"
import { sendOtp, verifyOtp } from "../services/otp"
import { recordPhase } from "../services/phase"
import { cn } from "../lib/utils"

type LoginMethod = "phone" | "email"

export function StudentLogin() {
    const navigate = useNavigate()
    const [searchParams] = useSearchParams()
    const { steps, completeLogin, setPaymentStatus, completeApplication, completeRegistration } = useSteps()
    const { login: authLogin } = useAuth()

    // ── Redirect if already logged in ─────────────────────────────────────
    useEffect(() => {
        if (steps.application === "completed") navigate("/dashboard", { replace: true })
        else if (steps.login === "completed") navigate("/application", { replace: true })
    }, [steps, navigate])

    // ── Login method tab ───────────────────────────────────────────────────
    const [method, setMethod] = useState<LoginMethod>("phone")

    // ── Phone state ────────────────────────────────────────────────────────
    const [phone, setPhone] = useState(() =>
        (searchParams.get("phone") || "").replace(/\D/g, "").slice(-10)
    )
    const phoneClean = phone.replace(/\D/g, "").slice(-10)
    const hasValidPhone = phoneClean.length === 10

    // ── Email state ────────────────────────────────────────────────────────
    const [email, setEmail] = useState("")
    const emailClean = email.trim().toLowerCase()
    const hasValidEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailClean)

    // ── OTP state (shared) ────────────────────────────────────────────────
    const [otp, setOtp] = useState("")
    const [showOtp, setShowOtp] = useState(false)
    const [sending, setSending] = useState(false)
    const [verifying, setVerifying] = useState(false)
    const [cooldown, setCooldown] = useState(0)

    useEffect(() => {
        if (cooldown <= 0) return
        const t = setInterval(() => setCooldown(c => (c <= 1 ? 0 : c - 1)), 1000)
        return () => clearInterval(t)
    }, [cooldown])

    // Reset OTP when switching method
    const switchMethod = (m: LoginMethod) => {
        setMethod(m)
        setShowOtp(false)
        setOtp("")
        setCooldown(0)
    }

    // ── Send OTP ───────────────────────────────────────────────────────────
    const handleSendOtp = async () => {
        if (method === "phone" && !hasValidPhone) {
            toast.error("Enter a valid 10-digit mobile number")
            return
        }
        if (method === "email" && !hasValidEmail) {
            toast.error("Enter a valid email address")
            return
        }
        setSending(true)
        try {
            const value = method === "phone" ? phoneClean : emailClean
            const res = await sendOtp(method, value)
            if (!res.success) {
                toast.error(res.message || "Failed to send OTP")
                return
            }
            setShowOtp(true)
            setOtp("")
            setCooldown(60)
            const dest = method === "phone" ? `+91 ${phoneClean}` : emailClean
            toast.success(`OTP sent to ${dest}`)
        } finally {
            setSending(false)
        }
    }

    // ── Verify OTP & login ────────────────────────────────────────────────
    const handleVerify = async () => {
        const code = otp.trim().replace(/\D/g, "").slice(0, 6)
        if (code.length < 6) { toast.error("Enter 6-digit OTP"); return }
        setVerifying(true)
        try {
            const value = method === "phone" ? phoneClean : emailClean
            const res = await verifyOtp(method, value, code)
            if (!res.success) {
                toast.error(res.message || "Invalid OTP")
                return
            }

            // Fetch registration details
            const q = method === "phone"
                ? `phone=${encodeURIComponent(phoneClean)}`
                : `email=${encodeURIComponent(emailClean)}`
            const detailsRes = await fetch(apiUrl(`/api/register/details/?${q}`))
            const details = await detailsRes.json().catch(() => ({}))

            if (!detailsRes.ok || !details?.user) {
                toast.error(details?.message || "Registration not found. Please register first.")
                return
            }

            const leadUser = details.user
            await recordPhase("login", leadUser.email, leadUser.phone)

            // Restore documents if previously uploaded
            if (details.documents?.files && Object.keys(details.documents.files).length > 0) {
                localStorage.setItem("vignan_restored_documents", JSON.stringify(details.documents))
            }

            completeRegistration()
            completeLogin()
            if (leadUser.payment_status === "completed" || leadUser.application_status === "completed") {
                setPaymentStatus("success")
            }
            if (leadUser.application_status === "completed") {
                completeApplication()
            }

            authLogin({
                name: leadUser.name,
                email: leadUser.email,
                phone: leadUser.phone || phoneClean,
                status: "logged_in",
                program: leadUser.program,
            })

            toast.success("Login successful!")
            navigate("/application")
        } catch {
            toast.error("Verification failed. Please try again.")
        } finally {
            setVerifying(false)
        }
    }

    const canSend = method === "phone" ? hasValidPhone : hasValidEmail

    return (
        <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50/30 to-slate-100 flex items-center justify-center p-4">
            <motion.div
                initial={{ opacity: 0, y: 24 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.45, ease: "easeOut" }}
                className="w-full max-w-md"
            >
                {/* Card */}
                <div className="bg-white rounded-3xl shadow-2xl shadow-blue-900/10 border border-slate-100 overflow-hidden">

                    {/* Header */}
                    <div className="bg-gradient-to-r from-blue-900 to-blue-700 px-8 py-7">
                        <div className="flex items-center gap-3 mb-1">
                            <ShieldCheck className="h-6 w-6 text-blue-200" />
                            <h1 className="text-xl font-black text-white tracking-tight">Student Login</h1>
                        </div>
                        <p className="text-blue-200 text-sm font-medium ml-9">
                            Verify your identity to access the admissions portal
                        </p>
                    </div>

                    <div className="p-8">
                        {/* Method tabs */}
                        <div className="flex bg-slate-100 rounded-2xl p-1 mb-7 gap-1">
                            {([
                                { id: "phone" as const, label: "Mobile OTP", icon: Phone },
                                { id: "email" as const, label: "Email OTP", icon: Mail },
                            ]).map(({ id, label, icon: Icon }) => (
                                <button
                                    key={id}
                                    onClick={() => switchMethod(id)}
                                    className={cn(
                                        "flex-1 flex items-center justify-center gap-2 py-2.5 rounded-xl text-sm font-bold transition-all duration-200",
                                        method === id
                                            ? "bg-white text-blue-800 shadow-sm shadow-slate-200"
                                            : "text-slate-500 hover:text-slate-700"
                                    )}
                                >
                                    <Icon className="h-3.5 w-3.5" />
                                    {label}
                                </button>
                            ))}
                        </div>

                        <AnimatePresence mode="wait">
                            <motion.div
                                key={method}
                                initial={{ opacity: 0, x: method === "phone" ? -16 : 16 }}
                                animate={{ opacity: 1, x: 0 }}
                                exit={{ opacity: 0 }}
                                transition={{ duration: 0.22 }}
                                className="space-y-5"
                            >
                                {/* ── Phone Input ── */}
                                {method === "phone" && (
                                    <div className="space-y-1.5">
                                        <label className="text-[11px] font-black uppercase text-slate-400 tracking-widest">
                                            Registered Mobile Number
                                        </label>
                                        <div className="flex gap-2">
                                            <div className="flex items-center px-3.5 bg-slate-100 rounded-xl text-slate-600 font-bold text-sm">
                                                +91
                                            </div>
                                            <input
                                                type="tel"
                                                maxLength={10}
                                                placeholder="10-digit mobile number"
                                                className="flex-1 rounded-xl border-2 border-slate-100 py-3 px-4 font-bold text-slate-900 focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 outline-none transition-all"
                                                value={phone}
                                                onChange={e => setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))}
                                                onKeyDown={e => e.key === "Enter" && !showOtp && handleSendOtp()}
                                            />
                                        </div>
                                    </div>
                                )}

                                {/* ── Email Input ── */}
                                {method === "email" && (
                                    <div className="space-y-1.5">
                                        <label className="text-[11px] font-black uppercase text-slate-400 tracking-widest">
                                            Registered Email Address
                                        </label>
                                        <input
                                            type="email"
                                            placeholder="your.email@example.com"
                                            className="w-full rounded-xl border-2 border-slate-100 py-3 px-4 font-medium text-slate-900 focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 outline-none transition-all"
                                            value={email}
                                            onChange={e => setEmail(e.target.value)}
                                            onKeyDown={e => e.key === "Enter" && !showOtp && handleSendOtp()}
                                        />
                                        <p className="text-[11px] text-slate-400 font-medium">
                                            OTP will be sent to this email via Google Mail
                                        </p>
                                    </div>
                                )}

                                {/* ── Send OTP button (before OTP is shown) ── */}
                                {!showOtp && (
                                    <Button
                                        className="w-full h-12 rounded-xl font-black text-sm bg-blue-800 hover:bg-blue-900 text-white transition-colors"
                                        onClick={handleSendOtp}
                                        disabled={!canSend || sending}
                                    >
                                        {sending ? (
                                            <span className="flex items-center gap-2">
                                                <RefreshCw className="h-4 w-4 animate-spin" />
                                                Sending OTP…
                                            </span>
                                        ) : (
                                            <span className="flex items-center gap-2">
                                                Send OTP <ArrowRight className="h-4 w-4" />
                                            </span>
                                        )}
                                    </Button>
                                )}

                                {/* ── OTP entry ── */}
                                <AnimatePresence>
                                    {showOtp && (
                                        <motion.div
                                            initial={{ opacity: 0, height: 0 }}
                                            animate={{ opacity: 1, height: "auto" }}
                                            exit={{ opacity: 0, height: 0 }}
                                            className="space-y-3"
                                        >
                                            <div className="p-4 bg-blue-50 rounded-2xl border border-blue-100">
                                                <p className="text-xs font-bold text-blue-700 mb-3">
                                                    OTP sent to{" "}
                                                    <span className="font-black">
                                                        {method === "phone" ? `+91 ${phoneClean}` : emailClean}
                                                    </span>
                                                </p>

                                                {/* 6-digit OTP boxes */}
                                                <div className="flex gap-2 mb-3">
                                                    <input
                                                        type="text"
                                                        inputMode="numeric"
                                                        maxLength={6}
                                                        placeholder="• • • • • •"
                                                        className="flex-1 rounded-xl border-2 border-blue-200 bg-white py-3 px-4 font-mono text-2xl font-black text-center text-blue-900 focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 outline-none tracking-[0.5em] transition-all"
                                                        value={otp}
                                                        onChange={e => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))}
                                                        onKeyDown={e => e.key === "Enter" && otp.length === 6 && handleVerify()}
                                                        autoFocus
                                                    />
                                                </div>

                                                <Button
                                                    className="w-full h-11 rounded-xl font-black text-sm bg-blue-800 hover:bg-blue-900 text-white"
                                                    onClick={handleVerify}
                                                    disabled={verifying || otp.length < 6}
                                                >
                                                    {verifying ? (
                                                        <span className="flex items-center gap-2">
                                                            <RefreshCw className="h-4 w-4 animate-spin" />
                                                            Verifying…
                                                        </span>
                                                    ) : (
                                                        "Verify & Login"
                                                    )}
                                                </Button>
                                            </div>

                                            {/* Resend / change */}
                                            <div className="flex items-center justify-between px-1">
                                                <button
                                                    type="button"
                                                    className="text-xs text-slate-500 hover:text-blue-700 font-bold transition-colors"
                                                    onClick={() => { setShowOtp(false); setOtp("") }}
                                                >
                                                    ← Change {method === "phone" ? "number" : "email"}
                                                </button>
                                                <button
                                                    type="button"
                                                    disabled={cooldown > 0}
                                                    onClick={handleSendOtp}
                                                    className="text-xs font-bold text-blue-700 disabled:text-slate-400 disabled:cursor-not-allowed transition-colors"
                                                >
                                                    {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend OTP"}
                                                </button>
                                            </div>
                                        </motion.div>
                                    )}
                                </AnimatePresence>
                            </motion.div>
                        </AnimatePresence>
                    </div>
                </div>

                {/* Footer */}
                <p className="text-center mt-5">
                    <button
                        type="button"
                        className="text-sm text-slate-500 hover:text-blue-800 font-semibold transition-colors"
                        onClick={() => navigate("/register")}
                    >
                        ← New student? Register here
                    </button>
                </p>
            </motion.div>
        </div>
    )
}
