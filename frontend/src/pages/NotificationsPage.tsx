import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, Bell, CheckCheck, Info } from 'lucide-react'
import { api } from '../api/client'
import type { NotificationList } from '../api/types'
import { dateTime, label as toLabel } from '../lib/format'
import { useWrite } from '../components/Outcome'
import { EmptyState, QueryView } from '../components/states'
import { Badge, Button, Card, PageBody, PageHeader, cx } from '../components/ui'

export default function NotificationsPage() {
  const query = useQuery({ queryKey: ['/api/notifications', 'page'], queryFn: () => api.get<NotificationList>('/api/notifications', { limit: 200 }) })
  const readAll = useWrite<void, NotificationList>(() => api.post<NotificationList>('/api/notifications/read-all'), { success: 'All notifications marked as read' })
  const read = useWrite<string, NotificationList>((id) => api.post<NotificationList>(`/api/notifications/${id}/read`), { silent: true })
  return (
    <div>
      <PageHeader
        title="Notifications"
        description="Things that need your attention: approvals, workflow results, imports and alerts addressed to you or your role."
        actions={
          <Button icon={<CheckCheck className="h-3.5 w-3.5" />} loading={readAll.isPending} disabled={!query.data?.unread} onClick={() => readAll.mutate()}>
            Mark all as read
          </Button>
        }
      />
      <PageBody>
        <Card pad={false}>
          <QueryView query={query}>
            {(data) =>
              data.items.length === 0 ? (
                <EmptyState title="No notifications" body="You are up to date." icon={<Bell className="h-4 w-4" />} />
              ) : (
                <ul className="divide-y divide-line" data-testid="notification-list">
                  {data.items.map((n) => {
                    const unread = !n.read_at
                    const warning = n.severity === 'warning' || n.severity === 'critical' || n.severity === 'error'
                    return (
                      <li key={n.id} className={cx('flex items-start gap-3 px-4 py-3', unread && 'bg-accent-soft/30')}>
                        {warning ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden /> : <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden />}
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                            {n.link ? (
                              <Link to={n.link} onClick={() => unread && read.mutate(n.id)} className={cx('text-sm text-fg hover:text-accent-text hover:underline', unread && 'font-semibold')}>
                                {n.title}
                              </Link>
                            ) : (
                              <span className={cx('text-sm text-fg', unread && 'font-semibold')}>{n.title}</span>
                            )}
                            <Badge>{toLabel(n.kind)}</Badge>
                            {unread ? <Badge tone="info">Unread</Badge> : null}
                          </div>
                          {n.body ? <div className="mt-0.5 text-sm text-fg-2">{n.body}</div> : null}
                          <div className="mt-0.5 text-xs text-fg-3">{dateTime(n.created_at)}</div>
                        </div>
                        {unread ? (
                          <Button size="sm" variant="ghost" loading={read.isPending && read.variables === n.id} onClick={() => read.mutate(n.id)}>
                            Mark as read
                          </Button>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              )
            }
          </QueryView>
        </Card>
      </PageBody>
    </div>
  )
}
