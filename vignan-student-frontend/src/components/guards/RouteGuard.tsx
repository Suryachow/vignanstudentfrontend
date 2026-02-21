import { Navigate, useLocation } from 'react-router-dom'
import { useSteps } from '../../store/StepContext'
import { useAuth } from '../../contexts/AuthContext'

/** Protects routes: no direct URL access without authentication. Login required first, then step order. */
export function RouteGuard({ children }: { children: React.ReactNode }) {
    const { user } = useAuth()
    const { canAccess } = useSteps()
    const location = useLocation()

    if (!user) {
        return <Navigate to="/login" replace state={{ from: location.pathname }} />
    }
    if (!canAccess(location.pathname)) {
        if (location.pathname === "/dashboard") return <Navigate to="/login" replace />
        return <Navigate to="/application" replace />
    }

    return <>{children}</>
}
