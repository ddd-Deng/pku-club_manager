export interface ActivityFilters {
  keyword?: string
  category?: string
  activityType?: string
  start?: string
  end?: string
}

export interface ActivityIntent {
  filters: ActivityFilters
  notice: string
}

export interface FoundActivity {
  id: string
  title: string
  clubName: string
  location: string
  startTime: string
  endTime: string
}
