import { useState } from "react"
import { useDisconnectGoogle, useGoogle, useRefreshGoogle } from "@/api/queries"
import { ApiErrorNotice } from "@/components/ApiErrorNotice"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"

const CONSENT_PREFIX = "https://accounts.google.com/"

export function GoogleCard() {
  const { data, error } = useGoogle()
  const refresh = useRefreshGoogle()
  const disconnect = useDisconnectGoogle()
  const [confirming, setConfirming] = useState(false)

  const canConnect = !!data && !data.connected && !!data.consent_url?.startsWith(CONSENT_PREFIX)

  return (
    <Card>
      <CardHeader>
        <CardTitle>Google</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? <ApiErrorNotice error={error} /> : null}
        {refresh.error ? <ApiErrorNotice error={refresh.error} /> : null}
        {disconnect.error ? <ApiErrorNotice error={disconnect.error} /> : null}
        {!data && !error ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
        {data ? (
          <>
            {data.connected ? (
              <div className="text-sm">
                <p className="font-medium text-ok">Connected</p>
                <p>{data.email}</p>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">{data.detail}</p>
            )}
            {data.note ? <p className="text-sm text-muted-foreground">{data.note}</p> : null}
            <div className="flex gap-2">
              {canConnect ? (
                <Button asChild>
                  <a href={data.consent_url ?? undefined} target="_blank" rel="noopener noreferrer">
                    Connect
                  </a>
                </Button>
              ) : null}
              <Button variant="outline" disabled={refresh.isPending} onClick={() => refresh.mutate()}>
                Refresh
              </Button>
              {data.connected ? (
                <Button variant="destructive" onClick={() => setConfirming(true)}>
                  Disconnect
                </Button>
              ) : null}
            </div>
          </>
        ) : null}
      </CardContent>
      <Dialog open={confirming} onOpenChange={setConfirming}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Disconnect Google</DialogTitle>
            <DialogDescription>
              Remove the local Google sign-in? Nano will lose Gmail and Calendar access until you connect again.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={disconnect.isPending}
              onClick={() => {
                disconnect.mutate()
                setConfirming(false)
              }}
            >
              Disconnect
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
