import { t } from '../i18n/index.mjs';
import { useApplication, useModel } from '../shared/application-context';
import { HelpTip, IconButton } from '../components/actions';
import { Checkbox } from '../components/ui/checkbox';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { FormSelect } from '../components/form-select';
import { InputGroup, InputGroupAddon, InputGroupInput } from '../components/ui/input-group';
import { RoamSettingsChoices, RoamDisplayChoices } from '../components/roam-playback';
import { SettingsRow } from '../components/settings-row';
import { LoaderCircle, Save } from 'lucide-react';
export function RoamSettings() {
  const app = useApplication(), state = useModel(app.model);
  const roamInput = (key: string) => ({ value: state.roamDraft[key], onChange: (event: React.ChangeEvent<HTMLInputElement>) => app.editRoam({ [key]: event.target.value }) });
  const relaxEnabled = state.roamDraft.relax_enabled !== false;
  return <form id="roam-form" className="settings-stack" onSubmit={event => { event.preventDefault(); void app.submitRoamSettings(); }}>
<fieldset id="roam-fields" className="settings-stack" disabled={state.roamSaving}>
<div className="form-grid">
<div className="settings-field"><Label htmlFor="roam-backend"><span className="field-caption">{t("生图 API")}<HelpTip text={t("云端 API 会接收提示词，可能产生费用；切换到云端 API 时会关闭自动预取。图片和反馈保存在本地。")} /></span></Label><FormSelect id="roam-backend" value={state.roamDraft.backend_id} onValueChange={value => app.editRoam({ backend_id: value })} options={[{ value: "", label: t("自动选择 API") }, ...state.backends.map((item: any) => ({ value: item.id, label: item.name }))]} /></div>
</div>
<div className="settings-field"><Label htmlFor="roam-canvas-mode"><span className="field-caption">{t('画幅')}<HelpTip text={t('使用当前生图 API 关联的画幅池；未关联时沿用 API 固定尺寸。锚点中固定画幅时优先使用锚点画幅。')} /></span></Label><FormSelect id="roam-canvas-mode" value={state.roamDraft.use_canvas_pool ? 'pool' : 'fixed'} onValueChange={value => app.editRoam({use_canvas_pool: value === 'pool'})} options={[{value: 'fixed', label: t('API 固定尺寸')}, {value: 'pool', label: t('随机画幅池')}]} /></div>
<RoamSettingsChoices value={state.roamDraft} onChange={app.editRoam} />
<RoamDisplayChoices value={state.roamDraft} onChange={app.editRoam} />
<div className="form-grid">
<div className="settings-field"><Label htmlFor="roam-prefetch-count"><span className="field-caption">{t("预取数量")}<HelpTip text={t("在当前图片后预备的张数；漫游页打开时按需补足，0 关闭自动预取。")} /></span></Label><Input id="roam-prefetch-count" {...roamInput("prefetch_count")} type="number" min="0" max="20" step="1" required /></div>
<div className="settings-field"><Label htmlFor="roam-max-history-images"><span className="field-caption">{t("历史图片数量上限")}<HelpTip text={t("仅计当前图片之前的漫游历史（0 关闭数量清理）。超限时最早的未喜欢图片及提示词 JSON 永久删除（取消喜欢保留 24 小时缓冲），喜欢的仅从漫游隐藏。")} /></span></Label><Input id="roam-max-history-images" {...roamInput("max_history_images")} type="number" min="0" max="100000" step="1" required /></div>
<div className="settings-field" hidden={state.roamDraft.playback_style === "scroll"}><Label htmlFor="roam-playback-interval"><span className="field-caption">{t("展示时间")}<HelpTip text={t("单张自动播放时，每张图片加载完成后开始计时；下一张未就绪时等待。")} /></span></Label><InputGroup><InputGroupInput disabled={state.roamDraft.playback_style === "scroll"} id="roam-playback-interval" {...roamInput("playback_interval_seconds")} aria-label={t("展示时间（秒）")} type="number" min="1" max="600" step="1" required /><InputGroupAddon align="inline-end">{t("秒")}</InputGroupAddon></InputGroup></div>
<div className="settings-field"><Label htmlFor="roam-candidate-count"><span className="field-caption">{t("候选组合数量")}<HelpTip text={t("标准模式每次准备的完整组合数；强力模式按倍数增加。候选越多通常等待越久，只影响新任务。")} /></span></Label><Input id="roam-candidate-count" {...roamInput("candidate_count")} type="number" min="1" max="20" step="1" required /></div>
<div className="settings-field"><Label htmlFor="roam-strong-candidate-multiplier"><span className="field-caption">{t("强力候选倍数")}<HelpTip text={t("强力模式的候选组合数量 = 候选组合数量 × 倍数。只影响新任务。")} /></span></Label><Input id="roam-strong-candidate-multiplier" {...roamInput("strong_candidate_multiplier")} type="number" min="1" max="5" step="1" required /></div>
<div className="settings-field"><Label htmlFor="roam-max-tags-limit"><span className="field-caption">{t("最大标签数")}<HelpTip text={t("漫游单次生成的正向标签总数上限（含预设固定词、锚点与随机标签），默认 45，0 表示不额外限制。预设固定词与锚点超过上限时会全部保留，不再补充随机标签。")} /></span></Label><Input id="roam-max-tags-limit" {...roamInput("max_tags_limit")} type="number" min="0" max="1000" step="1" required /></div>
</div>
<SettingsRow separated label={<><Label htmlFor="roam-relax-enabled">{t("宽松回退")}</Label><HelpTip text={t("锚点较多且严格共现候选不足时，自动放宽为高匹配度回退，避免随机标签减少或停滞。关闭后始终要求满足全部锚点的共现交集。")} /></>}>
  <div className="settings-row-checkbox"><Checkbox id="roam-relax-enabled" aria-label={t("宽松回退")} checked={relaxEnabled} onCheckedChange={next => app.editRoam({ relax_enabled: next === true })} /></div>
</SettingsRow>
<div className="form-grid" hidden={!relaxEnabled}>
<div className="settings-field"><Label htmlFor="roam-relax-min-anchors"><span className="field-caption">{t("触发锚点数")}<HelpTip text={t("至少达到该锚点数量时才启用宽松回退，默认 4。")} /></span></Label><Input id="roam-relax-min-anchors" {...roamInput("relax_min_anchors")} type="number" min="2" max="50" step="1" disabled={!relaxEnabled} required /></div>
<div className="settings-field"><Label htmlFor="roam-relax-pool-target"><span className="field-caption">{t("候选池目标数")}<HelpTip text={t("严格交集候选少于该数量时切换为宽松回退，并尽量维持该规模的候选池，默认 60。")} /></span></Label><Input id="roam-relax-pool-target" {...roamInput("relax_pool_target")} type="number" min="10" max="500" step="1" disabled={!relaxEnabled} required /></div>
</div>
</fieldset>
<div className="dialog-footer"><IconButton id="roam-save" type="submit" className={state.roamSaving ? '[&_svg]:animate-spin' : ''} icon={state.roamSaving ? LoaderCircle : Save} label={t("保存漫游设置")} disabled={state.roamSaving} aria-busy={state.roamSaving} /></div>
</form>;
}
