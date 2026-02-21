import { useState, useEffect } from "react"
import { useNavigate } from "react-router-dom"
import { motion, AnimatePresence } from "framer-motion"
import {
    Phone,
    Mail,
    User,
    MapPin,
    CheckCircle2,
    ChevronRight,
    ShieldCheck,
    Check,
    Globe,
    Zap,
    Users,
    Star,
    MessageSquare,
    Instagram,
    Facebook,
    Linkedin,
    Plus,
    Minus
} from "lucide-react"
import { Button } from "../components/ui/Button"
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from "../components/ui/Card"
import { useSteps } from "../store/StepContext"
import { useAuth } from "../contexts/AuthContext"
import { toast } from "sonner"
import { cn } from "../lib/utils"
import { apiUrl } from "../lib/api"
import { sendOtp, verifyOtp } from "../services/otp"
import { recordPhase } from "../services/phase"

export function Registration() {
    const navigate = useNavigate()
    const { steps, setOtpVerified, completeRegistration } = useSteps()
    const { login } = useAuth()

    useEffect(() => {
        if (steps.application === 'completed') {
            navigate("/dashboard")
        } else if (steps.registration === 'completed' && steps.login !== 'completed') {
            navigate("/login")
        } else if (steps.login === 'completed') {
            navigate("/application")
        }
    }, [steps.registration, steps.login, steps.payment, steps.application, navigate])

    // Form State
    const [formData, setFormData] = useState({
        fullName: "",
        email: "",
        phone: "",
        campus: "",
        program: "",
        specialization: "",
        password: "",
        confirm_password: "",
    })

    // Verification: student chooses ONE method (mobile OTP or email OTP)
    const [verificationMethod, setVerificationMethod] = useState<'phone' | 'email' | null>(null)
    const [isPhoneOtpVerified, setIsPhoneOtpVerified] = useState(false)
    const [isEmailOtpVerified, setIsEmailOtpVerified] = useState(false)
    const [showPhoneOtpModal, setShowPhoneOtpModal] = useState(false)
    const [showEmailOtpModal, setShowEmailOtpModal] = useState(false)
    const [phoneOtp, setPhoneOtp] = useState("")
    const [emailOtp, setEmailOtp] = useState("")
    const [isVerifyingPhone, setIsVerifyingPhone] = useState(false)
    const [isVerifyingEmail, setIsVerifyingEmail] = useState(false)
    const [activeFaq, setActiveFaq] = useState<number | null>(null)
    const [resendCooldownPhone, setResendCooldownPhone] = useState(0)
    const [resendCooldownEmail, setResendCooldownEmail] = useState(0)

    // Program Options
    const programOptions = {
        btech: [
            { value: "cse", label: "CSE (Computer Science and Engineering)" },
            { value: "cse_aiml", label: "CSE (AI & ML / Cyber Security / Data Science / IoT)" },
            { value: "ece", label: "ECE" },
            { value: "eee", label: "EEE" },
            { value: "it", label: "Information Technology (IT)" },
            { value: "mechanical", label: "Mechanical Engineering" },
            { value: "robotics", label: "Robotics & Automation" },
        ],
        management: [
            { value: "mba", label: "MBA" },
            { value: "bba", label: "BBA" },
        ],
        pharmacy: [
            { value: "bpharmacy", label: "B.Pharmacy" },
            { value: "pharmd", label: "Pharm D" },
        ],
        law: [
            { value: "bba_llb", label: "BBA.LLB" },
            { value: "ba_llb", label: "BA.LLB" },
        ],
        phd: [
            { value: "cse", label: "Computer Science & Engineering" },
            { value: "ece", label: "Electronics & Communication" },
            { value: "mechanical", label: "Mechanical Engineering" },
            { value: "biotech", label: "Biotechnology" },
            { value: "management", label: "Management Studies" },
        ]
    }

    const handleSendPhoneOtp = async () => {
        const phone = formData.phone.replace(/\D/g, "").slice(-10)
        if (phone.length !== 10) {
            toast.error("Please enter a valid 10-digit phone number")
            return
        }
        const result = await sendOtp("phone", phone)
        if (!result.success) {
            toast.error(result.message)
            return
        }
        setShowPhoneOtpModal(true)
        setResendCooldownPhone(60)
        toast.info(result.message || "OTP sent. Check your mobile or email.")
    }

    const handleSendEmailOtp = async () => {
        const email = (formData.email || "").trim()
        if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            toast.error("Please enter a valid email address")
            return
        }
        const result = await sendOtp("email", email)
        if (!result.success) {
            toast.error(result.message)
            return
        }
        setShowEmailOtpModal(true)
        setResendCooldownEmail(60)
        toast.info(result.message || "OTP sent. Check your mobile or email.")
    }

    const verifyPhoneOtp = async () => {
        const result = await verifyOtp("phone", formData.phone, phoneOtp)
        if (!result.success) {
            toast.error(result.message)
            return
        }
        setIsVerifyingPhone(true)
        setTimeout(() => {
            setIsVerifyingPhone(false)
            setIsPhoneOtpVerified(true)
            setShowPhoneOtpModal(false)
            setOtpVerified(true)
            toast.success("Phone verified successfully!")
        }, 500)
    }

    const verifyEmailOtp = async () => {
        const result = await verifyOtp("email", formData.email, emailOtp)
        if (!result.success) {
            toast.error(result.message)
            return
        }
        setIsVerifyingEmail(true)
        setTimeout(() => {
            setIsVerifyingEmail(false)
            setIsEmailOtpVerified(true)
            setShowEmailOtpModal(false)
            toast.success("Email verified successfully!")
        }, 500)
    }

    const [registrationSuccess, setRegistrationSuccess] = useState(false)

    useEffect(() => {
        if (resendCooldownPhone <= 0) return
        const t = setInterval(() => setResendCooldownPhone((c) => (c <= 1 ? 0 : c - 1)), 1000)
        return () => clearInterval(t)
    }, [resendCooldownPhone])
    useEffect(() => {
        if (resendCooldownEmail <= 0) return
        const t = setInterval(() => setResendCooldownEmail((c) => (c <= 1 ? 0 : c - 1)), 1000)
        return () => clearInterval(t)
    }, [resendCooldownEmail])

    const handleRegister = async (e: React.FormEvent) => {
        e.preventDefault()
        const email = (formData.email || "").trim()
        const phoneNum = formData.phone.replace(/\D/g, "").slice(-10)
        const hasEmail = !!email && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
        const hasPhone = phoneNum.length === 10
        if (!hasEmail || !hasPhone) return toast.error("Both email and 10-digit mobile number are required for follow-ups")
        if (!verificationMethod) return toast.error("Please choose how you want to verify: Mobile OTP or Email OTP")
        if (verificationMethod === "phone" && !isPhoneOtpVerified) return toast.error("Please verify your mobile number with OTP first")
        if (verificationMethod === "email" && !isEmailOtpVerified) return toast.error("Please verify your email with OTP first")
        if (!formData.program?.trim()) return toast.error("Program is required")
        if (!formData.campus?.trim()) return toast.error("Campus is required")
        if (!formData.specialization?.trim()) return toast.error("Specialization is required")

        if (formData.password) {
            if (formData.password.length < 8) {
                toast.error("Password must be at least 8 characters")
                return
            }
            if (formData.password !== formData.confirm_password) {
                toast.error("Password and Confirm password must match")
                return
            }
        }

        const doRegister = async () => {
            const res = await fetch(apiUrl("/api/student/register"), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: formData.fullName || "",
                    email,
                    phone: phoneNum,
                    password: formData.password || undefined,
                    confirm_password: formData.confirm_password || undefined,
                    program: formData.program?.trim() || "",
                    specialization: formData.specialization?.trim() || "",
                    campus: formData.campus?.trim() || "",
                }),
            })
            const data = await res.json().catch(() => ({}))
            if (!res.ok) {
                const msg = data?.detail || (Array.isArray(data?.detail) ? data.detail[0]?.msg : null) || "Registration failed"
                throw new Error(typeof msg === "string" ? msg : "Registration failed")
            }
            await recordPhase("registration", email, phoneNum)
        }

        toast.promise(doRegister(), {
            loading: "Creating your profile...",
            success: () => {
                completeRegistration()
                login({
                    name: formData.fullName,
                    email,
                    phone: formData.phone,
                    status: "registered",
                    program: formData.program,
                })
                setRegistrationSuccess(true)
                return "Thank you for registering! Proceed to login below."
            },
            error: (e: Error) => e?.message || "Registration failed. Check your data and try again.",
        })
    }

    return (
        <div className="bg-white selection:bg-primary/10">
            {/* Hero Section */}
            <section className="relative min-h-[90vh] flex items-center pt-20 overflow-hidden">
                <div className="absolute inset-0 z-0">
                    <img
                        src="https://images.unsplash.com/photo-1541339907198-e08756ebafe3?ixlib=rb-4.0.3&auto=format&fit=crop&w=2070&q=80"
                        alt="Hero"
                        className="w-full h-full object-cover opacity-20"
                    />
                    <div className="absolute inset-0 bg-gradient-to-tr from-white via-white/90 to-transparent" />
                </div>

                <div className="container px-4 mx-auto relative z-10">
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center">
                        <motion.div
                            initial={{ opacity: 0, x: -50 }}
                            animate={{ opacity: 1, x: 0 }}
                            transition={{ duration: 0.8 }}
                            className="space-y-8"
                        >
                            <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-primary/10 border border-primary/20 text-primary text-xs font-black uppercase tracking-widest">
                                <Zap className="h-4 w-4 fill-current" />
                                Admissions Open 2026-27
                            </div>
                            <h1 className="text-5xl lg:text-7xl font-black text-slate-900 tracking-tighter leading-[0.9]">
                                Empowering <span className="text-primary italic">Leaders</span> at Vignan's University
                            </h1>
                            <p className="text-lg text-slate-600 font-medium max-w-lg leading-relaxed">
                                Join a legacy of excellence where innovation meets opportunity. Shape your future with world-class programs and a community dedicated to your success.
                            </p>

                            <div className="flex flex-wrap gap-4">
                                <div className="flex items-center gap-3 bg-white px-6 py-4 rounded-2xl shadow-xl shadow-slate-200/50 border border-slate-100">
                                    <div className="h-10 w-10 rounded-xl bg-emerald-500/10 flex items-center justify-center text-emerald-600">
                                        <CheckCircle2 className="h-6 w-6" />
                                    </div>
                                    <div>
                                        <p className="text-[10px] uppercase font-black text-slate-400 tracking-wider">Placement</p>
                                        <p className="text-lg font-black text-slate-800">92% Rate</p>
                                    </div>
                                </div>
                                <div className="flex items-center gap-3 bg-white px-6 py-4 rounded-2xl shadow-xl shadow-slate-200/50 border border-slate-100">
                                    <div className="h-10 w-10 rounded-xl bg-primary/10 flex items-center justify-center text-primary">
                                        <Star className="h-6 w-6" />
                                    </div>
                                    <div>
                                        <p className="text-[10px] uppercase font-black text-slate-400 tracking-wider">Rating</p>
                                        <p className="text-lg font-black text-slate-800">NAAC A+</p>
                                    </div>
                                </div>
                            </div>
                        </motion.div>

                        <motion.div
                            initial={{ opacity: 0, y: 50 }}
                            animate={{ opacity: 1, y: 0 }}
                            transition={{ duration: 0.8, delay: 0.2 }}
                        >
                            <Card className="border-none shadow-2xl shadow-primary/20 bg-white/80 backdrop-blur-xl relative overflow-hidden">
                                <div className="absolute top-0 right-0 w-32 h-32 bg-primary/5 rounded-full -mr-16 -mt-16 blur-3xl" />
                                {registrationSuccess ? (
                                    <>
                                        <CardHeader className="pb-4 relative z-10 border-b border-slate-100">
                                            <CardTitle className="text-2xl font-black text-slate-900 tracking-tight">Thank you for registering</CardTitle>
                                            <CardDescription className="font-medium">Your profile has been created. Proceed to login to continue to application.</CardDescription>
                                        </CardHeader>
                                        <CardContent className="pt-8 pb-6 relative z-10">
                                            <p className="text-slate-600 font-medium mb-6">Use your email or mobile number to log in and complete your application process.</p>
                                            <Button
                                                className="w-full h-14 rounded-2xl text-lg font-black tracking-widest uppercase gap-3 shadow-xl shadow-primary/20"
                                                variant="accent"
                                                onClick={() => navigate("/login")}
                                            >
                                                Proceed to Login <ChevronRight className="h-5 w-5" />
                                            </Button>
                                        </CardContent>
                                    </>
                                ) : (
                                    <>
                                        <CardHeader className="pb-4 relative z-10 border-b border-slate-100">
                                            <CardTitle className="text-2xl font-black text-slate-900 tracking-tight">Apply for VSAT 2026</CardTitle>
                                            <CardDescription className="font-medium">Complete your registration to start the application process. Both email and mobile are required for follow-ups.</CardDescription>
                                        </CardHeader>
                                        <CardContent className="pt-6 relative z-10 space-y-4">
                                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Full Name</label>
                                                    <div className="relative group">
                                                        <User className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 group-focus-within:text-primary transition-colors" />
                                                        <input
                                                            type="text"
                                                            placeholder="Enter your name"
                                                            className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 pl-10 pr-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                            value={formData.fullName}
                                                            onChange={(e) => setFormData({ ...formData, fullName: e.target.value })}
                                                        />
                                                    </div>
                                                </div>
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Email Address (required)</label>
                                                    <div className="flex gap-2">
                                                        <div className="relative group flex-1">
                                                            <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 group-focus-within:text-primary transition-colors" />
                                                            <input
                                                                type="email"
                                                                placeholder="name@email.com"
                                                                disabled={isEmailOtpVerified}
                                                                className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 pl-10 pr-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all disabled:opacity-50 disabled:bg-slate-100"
                                                                value={formData.email}
                                                                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                                                            />
                                                        </div>
                                                        <Button
                                                            variant={isEmailOtpVerified ? "success" : "primary"}
                                                            size="lg"
                                                            className="px-6 rounded-xl font-black text-xs uppercase"
                                                            onClick={handleSendEmailOtp}
                                                            disabled={isEmailOtpVerified}
                                                        >
                                                            {isEmailOtpVerified ? <Check className="h-4 w-4 mr-2" /> : "Verify"}
                                                            {isEmailOtpVerified ? "Verified" : "Email OTP"}
                                                        </Button>
                                                    </div>
                                                </div>
                                            </div>

                                            <div className="space-y-1.5">
                                                <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Mobile Number (required)</label>
                                                <div className="flex gap-2">
                                                    <div className="relative group flex-1">
                                                        <Phone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400 group-focus-within:text-primary transition-colors" />
                                                        <input
                                                            type="tel"
                                                            maxLength={10}
                                                            placeholder="10-digit number"
                                                            disabled={isPhoneOtpVerified}
                                                            className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 pl-10 pr-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all disabled:opacity-50 disabled:bg-slate-100"
                                                            value={formData.phone}
                                                            onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                                                        />
                                                    </div>
                                                    <Button
                                                        variant={isPhoneOtpVerified ? "success" : "primary"}
                                                        size="lg"
                                                        className="px-6 rounded-xl font-black text-xs uppercase"
                                                        onClick={handleSendPhoneOtp}
                                                        disabled={isPhoneOtpVerified}
                                                    >
                                                        {isPhoneOtpVerified ? <Check className="h-4 w-4 mr-2" /> : "Verify"}
                                                        {isPhoneOtpVerified ? "Verified" : "Send OTP"}
                                                    </Button>
                                                </div>
                                            </div>

                                            <div className="p-4 bg-primary/5 border border-primary/20 rounded-2xl space-y-2">
                                                <p className="text-xs font-black uppercase text-slate-600 tracking-wider">Choose verification method (both email and mobile required; choose one for OTP verification)</p>
                                                <div className="flex flex-wrap gap-4">
                                                    <label className="flex items-center gap-2 cursor-pointer">
                                                        <input type="radio" name="verifyMethod" checked={verificationMethod === "phone"} onChange={() => setVerificationMethod("phone")} className="h-4 w-4 text-primary" />
                                                        <span className="text-sm font-bold">Verify with Mobile OTP</span>
                                                    </label>
                                                    <label className="flex items-center gap-2 cursor-pointer">
                                                        <input type="radio" name="verifyMethod" checked={verificationMethod === "email"} onChange={() => setVerificationMethod("email")} className="h-4 w-4 text-primary" />
                                                        <span className="text-sm font-bold">Verify with Email OTP</span>
                                                    </label>
                                                </div>
                                                <p className="text-[10px] text-slate-500">No access to email? Use Mobile OTP. No access to mobile? Use Email OTP.</p>
                                            </div>

                                            <div className="p-4 bg-slate-50 border border-slate-200 rounded-2xl space-y-3">
                                                <p className="text-xs font-black uppercase text-slate-600 tracking-wider">Optional: Set a password to log in with email/phone + password later</p>
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Password (min 8 characters)</label>
                                                    <input
                                                        type="password"
                                                        placeholder="Leave blank to use only OTP login"
                                                        className="w-full bg-white border-2 border-slate-100 rounded-xl py-3 px-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                        value={formData.password}
                                                        onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                                                    />
                                                </div>
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Confirm Password</label>
                                                    <input
                                                        type="password"
                                                        placeholder="Re-enter password"
                                                        className="w-full bg-white border-2 border-slate-100 rounded-xl py-3 px-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                        value={formData.confirm_password}
                                                        onChange={(e) => setFormData({ ...formData, confirm_password: e.target.value })}
                                                    />
                                                </div>
                                            </div>

                                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Campus</label>
                                                    <select
                                                        className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 px-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                        value={formData.campus}
                                                        onChange={(e) => setFormData({ ...formData, campus: e.target.value })}
                                                    >
                                                        <option value="">Select Campus</option>
                                                        <option value="guntur">Guntur (Main)</option>
                                                        <option value="hyderabad">Hyderabad</option>
                                                    </select>
                                                </div>
                                                <div className="space-y-1.5">
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Program</label>
                                                    <select
                                                        className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 px-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                        value={formData.program}
                                                        onChange={(e) => setFormData({ ...formData, program: e.target.value })}
                                                    >
                                                        <option value="">Select Program</option>
                                                        <option value="btech">B.Tech</option>
                                                        <option value="management">Management</option>
                                                        <option value="law">Law</option>
                                                        <option value="pharmacy">Pharmacy</option>
                                                        <option value="phd">Ph.D</option>
                                                    </select>
                                                </div>
                                            </div>

                                            {formData.program && (
                                                <motion.div
                                                    initial={{ opacity: 0, y: -10 }}
                                                    animate={{ opacity: 1, y: 0 }}
                                                    className="space-y-1.5"
                                                >
                                                    <label className="text-xs font-black uppercase text-slate-500 ml-1 tracking-wider text-[10px]">Specialization</label>
                                                    <select
                                                        className="w-full bg-slate-50 border-2 border-slate-100 rounded-xl py-3 px-4 text-sm font-bold focus:ring-4 focus:ring-primary/10 focus:border-primary outline-none transition-all"
                                                        value={formData.specialization}
                                                        onChange={(e) => setFormData({ ...formData, specialization: e.target.value })}
                                                    >
                                                        <option value="">Select Specialization</option>
                                                        {programOptions[formData.program as keyof typeof programOptions]?.map(opt => (
                                                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                                                        ))}
                                                    </select>
                                                </motion.div>
                                            )}

                                            <div className="flex items-start gap-3 p-4 bg-slate-50 rounded-2xl border border-slate-100 mt-2">
                                                <input type="checkbox" id="consent" className="mt-1 h-4 w-4 rounded border-slate-300 text-primary" defaultChecked />
                                                <label htmlFor="consent" className="text-[10px] font-bold text-slate-500 leading-tight uppercase tracking-tighter">
                                                    I agree to receive promotional and transactional updates via Phone/SMS/Email regarding my admission application.
                                                </label>
                                            </div>
                                        </CardContent>
                                        <CardFooter className="pb-8 pt-2">
                                            <Button
                                                className="w-full h-14 rounded-2xl text-lg font-black tracking-widest uppercase gap-3 shadow-xl shadow-primary/20"
                                                variant="accent"
                                                disabled={
                                                    !verificationMethod ||
                                                    (verificationMethod === "phone" && !isPhoneOtpVerified) ||
                                                    (verificationMethod === "email" && !isEmailOtpVerified) ||
                                                    !(formData.email?.trim() && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email.trim())) ||
                                                    formData.phone.replace(/\D/g, "").slice(-10).length !== 10 ||
                                                    !formData.program?.trim() ||
                                                    !formData.campus?.trim() ||
                                                    !formData.specialization?.trim()
                                                }
                                                onClick={handleRegister}
                                            >
                                                Register Now <ChevronRight className="h-5 w-5" />
                                            </Button>
                                        </CardFooter>
                                    </>
                                )}
                            </Card>
                        </motion.div>
                    </div>
                </div>

                {/* Event Ticker */}
                <div className="absolute bottom-0 w-full bg-slate-900 overflow-hidden py-4 border-t border-white/5">
                    <div className="container px-4 mx-auto flex items-center gap-12 whitespace-nowrap overflow-hidden">
                        {[
                            { date: "NOV 13", title: "VSAT ONLINE REGISTRATION OPENS", color: "text-primary" },
                            { date: "APR 15", title: "LAST DATE OF EXAMINATION APPLICATION", color: "text-rose-500" },
                            { date: "MAY 20", title: "RESULT ANNOUNCEMENT & COUNSELING", color: "text-emerald-500" },
                        ].map((event, i) => (
                            <div key={i} className="flex items-center gap-4 flex-shrink-0">
                                <span className={cn("text-xs font-black px-2 py-0.5 rounded", event.color, "bg-white/5")}>{event.date}</span>
                                <span className="text-white/80 font-bold text-[10px] tracking-[0.2em] uppercase">{event.title}</span>
                                <div className="h-1 w-1 bg-white/20 rounded-full" />
                            </div>
                        ))}
                    </div>
                </div>
            </section>

            {/* Step-by-Step Guide */}
            <section className="py-32 bg-[#f8fafc] overflow-hidden">
                <div className="container px-4 mx-auto text-center mb-16">
                    <h2 className="text-4xl font-black text-slate-900 tracking-tighter mb-4 uppercase">How to Apply</h2>
                    <p className="text-slate-500 font-bold tracking-widest text-xs">FOLLOW THESE SIMPLE STEPS TO UNLOCK YOUR FUTURE</p>
                </div>

                <div className="container px-4 mx-auto">
                    <div className="relative max-w-4xl mx-auto">
                        <div className="absolute left-1/2 top-0 bottom-0 w-1 bg-slate-200 -translate-x-1/2 hidden md:block" />

                        {[
                            { step: 1, title: "Register & Verify", desc: "Create your account and verify your mobile number via OTP.", color: "bg-primary" },
                            { step: 2, title: "Application Form", desc: "Pay the scholarship fee and fill in your academic details.", color: "bg-accent" },
                            { step: 3, title: "Documents", desc: "Upload your academic transcripts and identity proofs.", color: "bg-slate-900" },
                            { step: 4, title: "Slot Booking", desc: "Select your preferred date and time for the examination.", color: "bg-emerald-500" },
                            { step: 5, title: "Success", desc: "Download your hall ticket and you're ready to fly!", icon: Check, color: "bg-emerald-600" }
                        ].map((item, i) => (
                            <motion.div
                                key={i}
                                initial={{ opacity: 0, y: 30 }}
                                whileInView={{ opacity: 1, y: 0 }}
                                viewport={{ once: true }}
                                transition={{ delay: i * 0.1 }}
                                className={cn(
                                    "relative flex flex-col md:flex-row items-center gap-8 mb-12",
                                    i % 2 === 0 ? "md:flex-row" : "md:flex-row-reverse"
                                )}
                            >
                                <div className="flex-1 text-center md:text-right md:pr-12">
                                    {i % 2 === 0 && (
                                        <div className="bg-white p-6 rounded-3xl shadow-lg border border-slate-100 group hover:border-primary/30 transition-all duration-500">
                                            <h3 className="text-xl font-black text-slate-900 mb-2">{item.title}</h3>
                                            <p className="text-sm text-slate-500 font-medium leading-relaxed">{item.desc}</p>
                                        </div>
                                    )}
                                </div>
                                <div className={cn("h-12 w-12 rounded-2xl flex items-center justify-center text-white font-black text-xl shadow-xl transform rotate-12 z-10 shrink-0", item.color)}>
                                    {item.icon ? <item.icon className="h-6 w-6" /> : item.step}
                                </div>
                                <div className="flex-1 text-center md:text-left md:pl-12">
                                    {i % 2 !== 0 && (
                                        <div className="bg-white p-6 rounded-3xl shadow-lg border border-slate-100 group hover:border-primary/30 transition-all duration-500">
                                            <h3 className="text-xl font-black text-slate-900 mb-2">{item.title}</h3>
                                            <p className="text-sm text-slate-500 font-medium leading-relaxed">{item.desc}</p>
                                        </div>
                                    )}
                                </div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            </section>

            {/* About / Mission Section */}
            <section className="py-32 overflow-hidden">
                <div className="container px-4 mx-auto">
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-20 items-center">
                        <div className="relative">
                            <motion.div
                                initial={{ opacity: 0, scale: 0.9 }}
                                whileInView={{ opacity: 1, scale: 1 }}
                                viewport={{ once: true }}
                                className="relative z-10 rounded-3xl overflow-hidden shadow-2xl"
                            >
                                <img src="https://images.unsplash.com/photo-1523050854058-8df90110c9f1?ixlib=rb-4.0.3&auto=format&fit=crop&w=1000&q=80" alt="About" className="w-full grayscale hover:grayscale-0 transition-all duration-700" />
                            </motion.div>
                            <div className="absolute -bottom-10 -right-10 w-2/3 h-2/3 bg-primary/10 rounded-3xl -z-0" />
                            <div className="absolute top-10 left-10 p-4 bg-white rounded-2xl shadow-xl z-20 flex items-center gap-4 border border-slate-100">
                                <div className="h-10 w-10 bg-emerald-500 rounded-lg flex items-center justify-center text-white">
                                    <Globe className="h-6 w-6" />
                                </div>
                                <div>
                                    <p className="text-[10px] font-black uppercase text-slate-400">Global Ranking</p>
                                    <p className="text-sm font-black text-slate-900">#152 World Wide</p>
                                </div>
                            </div>
                        </div>

                        <div className="space-y-8">
                            <h2 className="text-4xl font-black text-slate-900 tracking-tighter leading-tight uppercase">
                                Empowering Future Leaders, <span className="text-primary italic">Driving Global Impact</span>
                            </h2>
                            <p className="text-slate-600 font-medium leading-relaxed">
                                At Vignan's University, we empower students to become innovators and leaders in their fields. Our world-class faculty and cutting-edge programs ensure every student is prepared for the challenges of tomorrow.
                            </p>

                            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                                <div className="p-6 bg-slate-50 rounded-3xl space-y-3">
                                    <div className="h-10 w-10 bg-primary/10 text-primary rounded-xl flex items-center justify-center">
                                        <Zap className="h-6 w-6" />
                                    </div>
                                    <h4 className="font-black text-slate-900 uppercase text-sm">Our Mission</h4>
                                    <p className="text-xs text-slate-500 font-medium leading-relaxed">To provide high quality academic programmes and contribute to technological development.</p>
                                </div>
                                <div className="p-6 bg-slate-50 rounded-3xl space-y-3">
                                    <div className="h-10 w-10 bg-accent/10 text-accent rounded-xl flex items-center justify-center">
                                        <Users className="h-6 w-6" />
                                    </div>
                                    <h4 className="font-black text-slate-900 uppercase text-sm">Our Vision</h4>
                                    <p className="text-xs text-slate-500 font-medium leading-relaxed">To produce internationally accepted professionals who are psychologically strong.</p>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </section>

            {/* Testimonials */}
            <section className="py-32 bg-slate-900 text-white overflow-hidden">
                <div className="container px-4 mx-auto text-center mb-20 space-y-4">
                    <h2 className="text-4xl font-black tracking-tighter uppercase italic">Voice of Excellence</h2>
                    <p className="text-white/40 font-bold tracking-[0.3em] uppercase text-xs">WORDS FROM DISTINGUISHED PERSONALITIES</p>
                </div>

                <div className="container px-4 mx-auto">
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
                        {[
                            { name: "Smt. Nirmala Sitharaman", role: "Finance Minister, India", text: "As India grows with technology, seize the unique opportunities and lead with innovation.", img: "https://i.pravatar.cc/150?u=1" },
                            { name: "Shri Nitin Gadkari", role: "Road Transport Minister", text: "Future lay in the conversion of knowledge into wealth. Vignan is leading this path.", img: "https://i.pravatar.cc/150?u=2" },
                            { name: "Shri Venkaiah Naidu", role: "Former Vice President", text: "Vignan is an educational hub in this part of the country, producing global gems.", img: "https://i.pravatar.cc/150?u=3" }
                        ].map((t, i) => (
                            <motion.div
                                key={i}
                                initial={{ opacity: 0, y: 20 }}
                                whileInView={{ opacity: 1, y: 0 }}
                                viewport={{ once: true }}
                                transition={{ delay: i * 0.1 }}
                                className="p-8 bg-white/5 border border-white/10 rounded-3xl backdrop-blur-lg hover:bg-white/10 transition-all duration-500 group"
                            >
                                <MessageSquare className="h-8 w-8 text-primary mb-6 opacity-50 group-hover:opacity-100 transition-opacity" />
                                <p className="text-white/80 font-medium italic mb-8 leading-relaxed">"{t.text}"</p>
                                <div className="flex items-center gap-4">
                                    <div className="h-12 w-12 rounded-full border-2 border-primary overflow-hidden">
                                        <img src={t.img} alt={t.name} className="w-full h-full object-cover" />
                                    </div>
                                    <div>
                                        <p className="font-black text-sm">{t.name}</p>
                                        <p className="text-[10px] text-white/50 uppercase font-black tracking-wider">{t.role}</p>
                                    </div>
                                </div>
                            </motion.div>
                        ))}
                    </div>
                </div>
            </section>

            {/* FAQ Section */}
            <section className="py-32 bg-white">
                <div className="container px-4 mx-auto max-w-3xl">
                    <div className="text-center mb-16 space-y-4">
                        <h2 className="text-4xl font-black text-slate-900 tracking-tighter uppercase">Support Center</h2>
                        <p className="text-slate-500 font-bold tracking-widest text-xs">FREQUENTLY ASKED QUESTIONS</p>
                    </div>

                    <div className="space-y-4">
                        {[
                            { q: "What is the age limit for VSAT 2026?", a: "Candidates born on or after 1st July 2003 with minimum 60% aggregate marks are eligible." },
                            { q: "What is the exam pattern?", a: "VSAT consists of 120 objective questions covering Mathematics/Biology, Physics, Chemistry, and English/Aptitude." },
                            { q: "When are the results announced?", a: "Typically, results are announced by the end of May, followed by counseling sessions." }
                        ].map((faq, i) => (
                            <div key={i} className="border-2 border-slate-100 rounded-2xl overflow-hidden hover:border-primary/20 transition-all shadow-sm">
                                <button
                                    className="w-full px-6 py-5 text-left flex items-center justify-between gap-4"
                                    onClick={() => setActiveFaq(activeFaq === i ? null : i)}
                                >
                                    <span className="font-black text-slate-800 tracking-tight">{faq.q}</span>
                                    {activeFaq === i ? <Minus className="h-5 w-5 text-primary" /> : <Plus className="h-5 w-5 text-slate-400" />}
                                </button>
                                <AnimatePresence>
                                    {activeFaq === i && (
                                        <motion.div
                                            initial={{ height: 0, opacity: 0 }}
                                            animate={{ height: "auto", opacity: 1 }}
                                            exit={{ height: 0, opacity: 0 }}
                                            className="px-6 pb-5 text-slate-500 font-medium text-sm leading-relaxed"
                                        >
                                            <div className="pt-2 border-t border-slate-100 mt-2">
                                                {faq.a}
                                            </div>
                                        </motion.div>
                                    )}
                                </AnimatePresence>
                            </div>
                        ))}
                    </div>
                </div>
            </section>

            {/* Premium Footer */}
            <footer className="bg-slate-900 pt-24 pb-12 border-t border-white/5">
                <div className="container px-4 mx-auto">
                    <div className="grid grid-cols-1 md:grid-cols-4 gap-12 mb-20">
                        <div className="md:col-span-2 space-y-8">
                            <div className="flex items-center gap-4">
                                <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-primary to-accent flex items-center justify-center shadow-lg">
                                    <ShieldCheck className="text-white h-7 w-7" />
                                </div>
                                <div>
                                    <span className="text-3xl font-black tracking-tighter text-white block leading-none">LeadSense</span>
                                    <span className="text-[10px] uppercase tracking-[0.4em] font-black text-primary">University Suite</span>
                                </div>
                            </div>
                            <p className="text-white/40 font-medium max-w-sm leading-relaxed">
                                Vignan's Foundation for Science, Technology and Research is a deemed university in Andhra Pradesh, India. Recognized for its commitment to academic excellence.
                            </p>
                            <div className="flex gap-4">
                                {[Facebook, Instagram, Linkedin].map((Icon, i) => (
                                    <button key={i} className="h-10 w-10 rounded-xl bg-white/5 flex items-center justify-center text-white/50 hover:bg-primary/20 hover:text-white transition-all transform hover:-translate-y-1">
                                        <Icon className="h-5 w-5" />
                                    </button>
                                ))}
                            </div>
                        </div>

                        <div className="space-y-6">
                            <h4 className="text-xs font-black uppercase text-primary tracking-[0.2em]">Contact Us</h4>
                            <div className="space-y-4 text-white/60 font-medium text-sm">
                                <p className="flex items-center gap-3"><MapPin className="h-4 w-4 text-white/20" /> Vadlamudi, Guntur, AP</p>
                                <p className="flex items-center gap-3"><Phone className="h-4 w-4 text-white/20" /> +91 7799 427 427</p>
                                <p className="flex items-center gap-3"><Mail className="h-4 w-4 text-white/20" /> admissions@vignan.ac.in</p>
                            </div>
                        </div>

                        <div className="space-y-6">
                            <h4 className="text-xs font-black uppercase text-primary tracking-[0.2em]">Quick Links</h4>
                            <div className="flex flex-col gap-3 text-white/60 font-black uppercase text-[10px] tracking-widest">
                                <a href="#" className="hover:text-white transition-colors">Privacy Policy</a>
                                <a href="#" className="hover:text-white transition-colors">Student Handbook</a>
                                <a href="#" className="hover:text-white transition-colors">Scholarship Portal</a>
                                <a href="#" className="hover:text-white transition-colors">Exam Cell</a>
                            </div>
                        </div>
                    </div>

                    <div className="pt-12 border-t border-white/5 flex flex-col md:flex-row justify-between items-center gap-6">
                        <p className="text-white/20 text-[10px] font-black uppercase tracking-widest italic">
                            © 2026 VFSTR. Powered by Neuraltrix AI
                        </p>
                        <div className="flex gap-8">
                            <img src="https://vignan.ac.in/assets/img/Deemed.svg" alt="Deemed" className="h-8 opacity-40 grayscale inverted" />
                        </div>
                    </div>
                </div>
            </footer>

            {/* Phone OTP Modal */}
            <AnimatePresence>
                {showPhoneOtpModal && (
                    <div className="fixed inset-0 z-[100] flex items-center justify-center px-4">
                        <motion.div
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            exit={{ opacity: 0 }}
                            className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm"
                            onClick={() => setShowPhoneOtpModal(false)}
                        />
                        <motion.div
                            initial={{ scale: 0.9, opacity: 0, y: 20 }}
                            animate={{ scale: 1, opacity: 1, y: 0 }}
                            exit={{ scale: 0.9, opacity: 0, y: 20 }}
                            className="bg-white rounded-3xl p-8 w-full max-w-md relative z-[110] shadow-2xl border border-slate-100"
                        >
                            <div className="text-center mb-8">
                                <div className="h-16 w-16 bg-primary/10 rounded-2xl flex items-center justify-center text-primary mx-auto mb-4">
                                    <Phone className="h-8 w-8" />
                                </div>
                                <h3 className="text-2xl font-black text-slate-900 tracking-tight">Verify Phone</h3>
                                <p className="text-sm text-slate-500 font-medium mt-1">We've sent a 6-digit code to +91 {formData.phone}</p>
                            </div>
                            <div className="space-y-6">
                                <input
                                    type="text"
                                    maxLength={6}
                                    placeholder="0 0 0 0 0 0"
                                    className="w-full h-16 text-center text-3xl font-black border-2 border-slate-100 rounded-2xl focus:border-primary focus:ring-4 focus:ring-primary/10 transition-all outline-none tracking-[0.5em]"
                                    value={phoneOtp}
                                    onChange={(e) => setPhoneOtp(e.target.value.replace(/\D/g, ""))}
                                />
                                <div className="flex gap-4">
                                    <Button variant="ghost" className="flex-1 rounded-xl" onClick={() => setShowPhoneOtpModal(false)}>Cancel</Button>
                                    <Button variant="primary" className="flex-1 rounded-xl h-12 font-black uppercase shadow-lg shadow-primary/20" onClick={verifyPhoneOtp} isLoading={isVerifyingPhone}>
                                        Verify OTP
                                    </Button>
                                </div>
                                <p className="text-center text-[11px] font-bold text-slate-400 uppercase tracking-widest">Enter the OTP sent to your mobile.</p>
                                <div className="text-center pt-2">
                                    <button
                                        type="button"
                                        disabled={resendCooldownPhone > 0}
                                        onClick={() => handleSendPhoneOtp()}
                                        className="text-sm font-bold text-primary disabled:text-slate-400 disabled:cursor-not-allowed"
                                    >
                                        {resendCooldownPhone > 0 ? `Resend OTP in ${resendCooldownPhone}s` : "Resend OTP"}
                                    </button>
                                </div>
                            </div>
                        </motion.div>
                    </div>
                )}
            </AnimatePresence>
            {/* Email OTP Modal */}
            <AnimatePresence>
                {showEmailOtpModal && (
                    <div className="fixed inset-0 z-[100] flex items-center justify-center px-4">
                        <motion.div
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            exit={{ opacity: 0 }}
                            className="absolute inset-0 bg-slate-900/60 backdrop-blur-sm"
                            onClick={() => setShowEmailOtpModal(false)}
                        />
                        <motion.div
                            initial={{ scale: 0.9, opacity: 0, y: 20 }}
                            animate={{ scale: 1, opacity: 1, y: 0 }}
                            exit={{ scale: 0.9, opacity: 0, y: 20 }}
                            className="bg-white rounded-3xl p-8 w-full max-w-md relative z-[110] shadow-2xl border border-slate-100"
                        >
                            <div className="text-center mb-8">
                                <div className="h-16 w-16 bg-primary/10 rounded-2xl flex items-center justify-center text-primary mx-auto mb-4">
                                    <Mail className="h-8 w-8" />
                                </div>
                                <h3 className="text-2xl font-black text-slate-900 tracking-tight">Verify Email</h3>
                                <p className="text-sm text-slate-500 font-medium mt-1">We've sent a 6-digit code to {formData.email}</p>
                            </div>
                            <div className="space-y-6">
                                <input
                                    type="text"
                                    maxLength={6}
                                    placeholder="0 0 0 0 0 0"
                                    className="w-full h-16 text-center text-3xl font-black border-2 border-slate-100 rounded-2xl focus:border-primary focus:ring-4 focus:ring-primary/10 transition-all outline-none tracking-[0.5em]"
                                    value={emailOtp}
                                    onChange={(e) => setEmailOtp(e.target.value.replace(/\D/g, ""))}
                                />
                                <div className="flex gap-4">
                                    <Button variant="ghost" className="flex-1 rounded-xl" onClick={() => setShowEmailOtpModal(false)}>Cancel</Button>
                                    <Button variant="primary" className="flex-1 rounded-xl h-12 font-black uppercase shadow-lg shadow-primary/20" onClick={verifyEmailOtp} isLoading={isVerifyingEmail}>
                                        Verify OTP
                                    </Button>
                                </div>
                                <p className="text-center text-[11px] font-bold text-slate-400 uppercase tracking-widest">Enter the OTP sent to your email.</p>
                                <div className="text-center pt-2">
                                    <button
                                        type="button"
                                        disabled={resendCooldownEmail > 0}
                                        onClick={() => handleSendEmailOtp()}
                                        className="text-sm font-bold text-primary disabled:text-slate-400 disabled:cursor-not-allowed"
                                    >
                                        {resendCooldownEmail > 0 ? `Resend OTP in ${resendCooldownEmail}s` : "Resend OTP"}
                                    </button>
                                </div>
                            </div>
                        </motion.div>
                    </div>
                )}
            </AnimatePresence>
        </div>
    )
}
