import { type ReactNode, useCallback, useMemo } from 'react'
import { QueryMode, QueryRequest } from '@/api/lightrag'
import Checkbox from '@/components/ui/Checkbox'
import Input from '@/components/ui/Input'
import UserPromptInputWithHistory from '@/components/ui/UserPromptInputWithHistory'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/Select'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/Tooltip'
import { useSettingsStore } from '@/stores/settings'
import { useTranslation } from 'react-i18next'
import { RotateCcw } from 'lucide-react'
import { cn } from '@/lib/utils'

const ResetButton = ({ onClick, title, compact }: { onClick: () => void; title: string; compact?: boolean }) => (
  <TooltipProvider>
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={onClick}
          className={cn(
            'rounded transition-colors hover:bg-gray-100 dark:hover:bg-gray-800',
            compact ? 'p-0.5' : 'p-1'
          )}
          title={title}
        >
          <RotateCcw className="h-3 w-3 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200" />
        </button>
      </TooltipTrigger>
      <TooltipContent side="left">
        <p>{title}</p>
      </TooltipContent>
    </Tooltip>
  </TooltipProvider>
)

const FieldLabel = ({
  htmlFor,
  tooltip,
  className,
  children,
}: {
  htmlFor: string
  tooltip: string
  className: string
  children: ReactNode
}) => (
  <TooltipProvider>
    <Tooltip>
      <TooltipTrigger asChild>
        <label htmlFor={htmlFor} className={className}>
          {children}
        </label>
      </TooltipTrigger>
      <TooltipContent side="left">
        <p>{tooltip}</p>
      </TooltipContent>
    </Tooltip>
  </TooltipProvider>
)

const NumberField = ({
  id,
  label,
  tooltip,
  settingKey,
  fallback,
  placeholder,
  value,
  resetKey,
  labelClassName,
  controlHeight,
  handleChange,
  handleReset,
  compact,
}: {
  id: string
  label: string
  tooltip: string
  settingKey: keyof QueryRequest
  fallback: number
  placeholder: string
  value: number | string | undefined
  resetKey: keyof DefaultQueryValues
  labelClassName: string
  controlHeight: string
  handleChange: (key: keyof QueryRequest, value: any) => void
  handleReset: (key: keyof DefaultQueryValues) => void
  compact?: boolean
}) => (
  <div className="min-w-0">
    <FieldLabel htmlFor={id} tooltip={tooltip} className={labelClassName}>
      {label}
    </FieldLabel>
    <div className={cn('flex items-center', compact ? 'gap-0.5' : 'gap-1')}>
      <Input
        id={id}
        type="number"
        value={value ?? ''}
        onChange={(e) => {
          const nextValue = e.target.value
          handleChange(settingKey, nextValue === '' ? '' : parseInt(nextValue) || 0)
        }}
        onBlur={(e) => {
          const nextValue = e.target.value
          if (nextValue === '' || isNaN(parseInt(nextValue))) {
            handleChange(settingKey, fallback)
          }
        }}
        min={1}
        placeholder={placeholder}
        className={cn(
          'min-w-0 flex-1 pr-2 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none [-moz-appearance:textfield]',
          controlHeight
        )}
      />
      <ResetButton compact={compact} onClick={() => handleReset(resetKey)} title="Reset to default" />
    </div>
  </div>
)

const ToggleField = ({
  id,
  label,
  tooltip,
  checked,
  onCheckedChange,
}: {
  id: string
  label: string
  tooltip: string
  checked?: boolean
  onCheckedChange: (checked: boolean) => void
}) => (
  <div className="flex min-w-0 items-center gap-1.5 rounded-md border border-border/60 px-2 py-1">
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <label htmlFor={id} className="min-w-0 flex-1 cursor-help truncate text-[11px] leading-none">
            {label}
          </label>
        </TooltipTrigger>
        <TooltipContent side="left">
          <p>{tooltip}</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
    <Checkbox
      className="shrink-0 cursor-pointer"
      id={id}
      checked={checked}
      onCheckedChange={onCheckedChange}
    />
  </div>
)

type DefaultQueryValues = {
  mode: QueryMode
  top_k: number
  chunk_top_k: number
  max_entity_tokens: number
  max_relation_tokens: number
  max_total_tokens: number
}

interface QuerySettingsProps {
  className?: string
  compact?: boolean
  hideHeader?: boolean
}

export default function QuerySettings({ className, compact = false, hideHeader = false }: QuerySettingsProps) {
  const { t } = useTranslation()
  const querySettings = useSettingsStore((state) => state.querySettings)
  const userPromptHistory = useSettingsStore((state) => state.userPromptHistory)

  const handleChange = useCallback((key: keyof QueryRequest, value: any) => {
    useSettingsStore.getState().updateQuerySettings({ [key]: value })
  }, [])

  const handleSelectFromHistory = useCallback((prompt: string) => {
    handleChange('user_prompt', prompt)
  }, [handleChange])

  const handleDeleteFromHistory = useCallback((index: number) => {
    const newHistory = [...userPromptHistory]
    newHistory.splice(index, 1)
    useSettingsStore.getState().setUserPromptHistory(newHistory)
  }, [userPromptHistory])

  const defaultValues = useMemo(() => ({
    mode: 'naive' as QueryMode,
    top_k: 40,
    chunk_top_k: 20,
    max_entity_tokens: 6000,
    max_relation_tokens: 8000,
    max_total_tokens: 30000,
  }), [])

  const handleReset = useCallback((key: keyof typeof defaultValues) => {
    handleChange(key, defaultValues[key])
  }, [handleChange, defaultValues])

  const labelClassName = compact ? 'mb-1 block truncate text-[11px] font-medium leading-none' : 'ml-1 cursor-help'
  const controlHeight = compact ? 'h-7 text-xs' : 'h-9'
  const numberGridClassName = compact ? 'grid grid-cols-2 gap-x-2 gap-y-1.5' : 'grid grid-cols-1 gap-3 sm:grid-cols-2'
  const toggleGridClassName = compact ? 'grid grid-cols-2 gap-1.5' : 'grid grid-cols-1 gap-2 sm:grid-cols-2'

  return (
    <Card className={cn('flex w-[280px] shrink-0 flex-col', className)}>
      {!hideHeader && (
        <CardHeader className={compact ? 'px-3 pt-3 pb-2' : 'px-4 pt-4 pb-2'}>
          <CardTitle>{t('retrievePanel.querySettings.parametersTitle')}</CardTitle>
          <CardDescription className="sr-only">{t('retrievePanel.querySettings.parametersDescription')}</CardDescription>
        </CardHeader>
      )}
      <CardContent className="m-0 flex grow flex-col p-0 text-xs">
        <div className="relative size-full">
          <div className={cn('absolute inset-0 overflow-auto', compact ? 'space-y-1.5 px-1 pr-2' : 'flex flex-col gap-2 px-2 pr-2')}>
            <div>
              <FieldLabel
                htmlFor="user_prompt"
                tooltip={t('retrievePanel.querySettings.userPromptTooltip')}
                className={labelClassName}
              >
                {t('retrievePanel.querySettings.userPrompt')}
              </FieldLabel>
              <UserPromptInputWithHistory
                id="user_prompt"
                value={querySettings.user_prompt || ''}
                onChange={(value) => handleChange('user_prompt', value)}
                onSelectFromHistory={handleSelectFromHistory}
                onDeleteFromHistory={handleDeleteFromHistory}
                history={userPromptHistory}
                placeholder={t('retrievePanel.querySettings.userPromptPlaceholder')}
                className={controlHeight}
              />
            </div>

            <div>
              <FieldLabel
                htmlFor="query_mode_select"
                tooltip={t('retrievePanel.querySettings.queryModeTooltip')}
                className={labelClassName}
              >
                {t('retrievePanel.querySettings.queryMode')}
              </FieldLabel>
              <div className="flex items-center gap-1">
                <Select value={querySettings.mode} onValueChange={(v) => handleChange('mode', v as QueryMode)}>
                  <SelectTrigger
                    id="query_mode_select"
                    className={cn(
                      'flex-1 cursor-pointer text-left focus:ring-0 focus:ring-offset-0 focus:outline-0 active:right-0 [&>span]:line-clamp-1 [&>span]:break-all',
                      controlHeight
                    )}
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      <SelectItem value="naive">{t('retrievePanel.querySettings.queryModeOptions.naive')}</SelectItem>
                      <SelectItem value="local">{t('retrievePanel.querySettings.queryModeOptions.local')}</SelectItem>
                      <SelectItem value="global">{t('retrievePanel.querySettings.queryModeOptions.global')}</SelectItem>
                      <SelectItem value="hybrid">{t('retrievePanel.querySettings.queryModeOptions.hybrid')}</SelectItem>
                      <SelectItem value="mix">{t('retrievePanel.querySettings.queryModeOptions.mix')}</SelectItem>
                      <SelectItem value="bypass">{t('retrievePanel.querySettings.queryModeOptions.bypass')}</SelectItem>
                    </SelectGroup>
                  </SelectContent>
                </Select>
                <ResetButton compact={compact} onClick={() => handleReset('mode')} title="Reset to default (Naive)" />
              </div>
            </div>

            <div className={numberGridClassName}>
              <NumberField
                id="top_k"
                label={t('retrievePanel.querySettings.topK')}
                tooltip={t('retrievePanel.querySettings.topKTooltip')}
                settingKey="top_k"
                fallback={40}
                placeholder={t('retrievePanel.querySettings.topKPlaceholder')}
                value={querySettings.top_k}
                resetKey="top_k"
                labelClassName={labelClassName}
                controlHeight={controlHeight}
                handleChange={handleChange}
                handleReset={handleReset}
                compact={compact}
              />
              <NumberField
                id="chunk_top_k"
                label={t('retrievePanel.querySettings.chunkTopK')}
                tooltip={t('retrievePanel.querySettings.chunkTopKTooltip')}
                settingKey="chunk_top_k"
                fallback={20}
                placeholder={t('retrievePanel.querySettings.chunkTopKPlaceholder')}
                value={querySettings.chunk_top_k}
                resetKey="chunk_top_k"
                labelClassName={labelClassName}
                controlHeight={controlHeight}
                handleChange={handleChange}
                handleReset={handleReset}
                compact={compact}
              />
              <NumberField
                id="max_entity_tokens"
                label={t('retrievePanel.querySettings.maxEntityTokens')}
                tooltip={t('retrievePanel.querySettings.maxEntityTokensTooltip')}
                settingKey="max_entity_tokens"
                fallback={6000}
                placeholder={t('retrievePanel.querySettings.maxEntityTokensPlaceholder')}
                value={querySettings.max_entity_tokens}
                resetKey="max_entity_tokens"
                labelClassName={labelClassName}
                controlHeight={controlHeight}
                handleChange={handleChange}
                handleReset={handleReset}
                compact={compact}
              />
              <NumberField
                id="max_relation_tokens"
                label={t('retrievePanel.querySettings.maxRelationTokens')}
                tooltip={t('retrievePanel.querySettings.maxRelationTokensTooltip')}
                settingKey="max_relation_tokens"
                fallback={8000}
                placeholder={t('retrievePanel.querySettings.maxRelationTokensPlaceholder')}
                value={querySettings.max_relation_tokens}
                resetKey="max_relation_tokens"
                labelClassName={labelClassName}
                controlHeight={controlHeight}
                handleChange={handleChange}
                handleReset={handleReset}
                compact={compact}
              />
              <div className={compact ? undefined : 'sm:col-span-2'}>
                <NumberField
                  id="max_total_tokens"
                  label={t('retrievePanel.querySettings.maxTotalTokens')}
                  tooltip={t('retrievePanel.querySettings.maxTotalTokensTooltip')}
                  settingKey="max_total_tokens"
                  fallback={30000}
                  placeholder={t('retrievePanel.querySettings.maxTotalTokensPlaceholder')}
                  value={querySettings.max_total_tokens}
                  resetKey="max_total_tokens"
                  labelClassName={labelClassName}
                  controlHeight={controlHeight}
                  handleChange={handleChange}
                  handleReset={handleReset}
                  compact={compact}
                />
              </div>
            </div>

            <div className={toggleGridClassName}>
              <ToggleField
                id="enable_rerank"
                label={t('retrievePanel.querySettings.enableRerank')}
                tooltip={t('retrievePanel.querySettings.enableRerankTooltip')}
                checked={querySettings.enable_rerank}
                onCheckedChange={(checked) => handleChange('enable_rerank', checked)}
              />
              <ToggleField
                id="design_strength_check"
                label="Design Strength Check"
                tooltip="Run structural design-strength verification on top of the RAG answer."
                checked={querySettings.design_strength_check ?? false}
                onCheckedChange={(checked) => handleChange('design_strength_check', checked)}
              />
              <ToggleField
                id="only_need_context"
                label={t('retrievePanel.querySettings.onlyNeedContext')}
                tooltip={t('retrievePanel.querySettings.onlyNeedContextTooltip')}
                checked={querySettings.only_need_context}
                onCheckedChange={(checked) => {
                  handleChange('only_need_context', checked)
                  if (checked) handleChange('only_need_prompt', false)
                }}
              />
              <ToggleField
                id="only_need_prompt"
                label={t('retrievePanel.querySettings.onlyNeedPrompt')}
                tooltip={t('retrievePanel.querySettings.onlyNeedPromptTooltip')}
                checked={querySettings.only_need_prompt}
                onCheckedChange={(checked) => {
                  handleChange('only_need_prompt', checked)
                  if (checked) handleChange('only_need_context', false)
                }}
              />
              <ToggleField
                id="stream"
                label={t('retrievePanel.querySettings.streamResponse')}
                tooltip={t('retrievePanel.querySettings.streamResponseTooltip')}
                checked={querySettings.stream}
                onCheckedChange={(checked) => handleChange('stream', checked)}
              />
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
