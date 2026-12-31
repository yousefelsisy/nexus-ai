import { Component, ErrorInfo, ReactNode } from 'react'
import { t } from '../i18n'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
  error: Error | null
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, error: null }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('ErrorBoundary caught:', error, info.componentStack)
  }

  // A failed lazy-chunk fetch (offline, or a stale tab after an update)
  // caches the rejected import, so resetting state re-throws forever;
  // only a reload can recover. Its raw message also leaks the internal
  // asset URL, so show the friendly line instead.
  isChunkLoadError = () =>
    // "Unable to preload CSS for <url>" is Vite's CSS-preload variant
    // of the same failure (backend died mid-use, sweep 2026-12-31
    // 04:54); it leaked the internal asset URL in the raw message.
    /dynamically imported module|loading chunk|chunkloaderror|unable to preload css|importing a module script failed/i.test(
      this.state.error?.message ?? '',
    )

  retry = () => {
    if (this.isChunkLoadError()) {
      window.location.reload()
      return
    }
    this.setState({ hasError: false, error: null })
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return (
      <div className="error-boundary" role="alert">
        <h2>{t("حدث خطأ غير متوقع")}</h2>
        <p>
          {this.isChunkLoadError()
            ? t("حدث خطأ، حاول مرة أخرى أو تخطَّ هذه الخطوة.")
            : this.state.error?.message}
        </p>
        <button type="button" onClick={this.retry}>{t("إعادة المحاولة")}</button>
      </div>
    )
  }
}
