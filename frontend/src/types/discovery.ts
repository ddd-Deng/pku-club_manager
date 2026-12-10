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

export interface ClubSuggestions {
  clubs: {
    id: string
    name: string
    reasons: { interest: string; field: string; quote: string }[]
    activity: { id: string; title: string; startTime: string } | null
  }[]
  preferences: { interests: string[]; avoid: string[]; upcoming: boolean; questions: string[] }
}

export interface FoundActivity {
  id: string
  title: string
  clubName: string
  location: string
  startTime: string
  endTime: string
}

export interface ComparisonCriteria {
  days: number
  fields: ('activities' | 'recruitment' | 'profile')[]
  note: string
}
export interface ClubComparison {
  criteria: ComparisonCriteria
  clubs: {
    id: string
    name: string
    profile?: string
    activityCount?: number
    activities?: { id: string; title: string; startTime: string }[]
    recruitment?: { title: string; content: string; deadline: string } | null
  }[]
}
