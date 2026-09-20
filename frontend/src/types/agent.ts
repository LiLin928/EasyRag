export interface Agent {
  id: string
  name: string
  desc: string
  model: string
  prompt: string
  temp: number
  maxtok: string
  tools: string[]
  kbs: string[]
  wfs: string[]
  mcps: string[]
  skills: string[]
  enabled: boolean
  lastActive: string
  createdAt: string
}