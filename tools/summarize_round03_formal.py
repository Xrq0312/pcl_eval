"""Summarize the admitted formal evidence without inventing missing causal links."""
import argparse,collections,csv,gzip,json,subprocess
from pathlib import Path
from round03_diagnostics import read_json,write_text,write_csv
BASE=Path('results/integration_round02_round03')
def terminal_interval(record):
    exclusive=[s for s in record['stages'] if s['ownership']=='exclusive']
    good=[i for i,s in enumerate(exclusive) if s['adequate_same_type_support'] is True]
    if exclusive and exclusive[-1]['adequate_same_type_support'] is True:
        return 'official_match_vs_same_type_witness','final','final'
    if good:
        i=good[-1];return 'exclusive_complete_support_lost',exclusive[i]['stage'],exclusive[i+1]['stage'] if i+1<len(exclusive) else 'final'
    potential=[s for s in record['stages'] if s['ownership']=='potential' and s['adequate_same_type_support'] is True]
    if potential:return 'potential_complete_support_not_realized',potential[-1]['stage'],'surface_competed'
    return 'no_complete_same_type_support_in_recorded_exclusive_path',None,'final'
def main():
    p=argparse.ArgumentParser();p.add_argument('--formal',type=Path,default=BASE/'formal');a=p.parse_args();records=read_json(a.formal/'normalized_attribution.json.gz')['records'];rows=[]
    for r in records:
        if r['provenance']['role']!='current_fixed' or not r['official_final']['primary_large_face'] or r['official_final']['complete']:continue
        face=r['official_final'];category,start,end=terminal_interval(r);potential=[s for s in r['stages'] if s['ownership']=='potential'];last=potential[-1] if potential else None
        row=dict(experiment=r['config_id'].split('_')[0],profile=r['config_id'].split('_')[-1],scene=r['scene'],seed=r['seed'],gt=r['gt'],type=r['gt_type'],coverage=face['coverage'],purity=face['purity'],correct_type=face['correct_type'],matched_prediction=face['pred'],fragments=face['substantial_prediction_fragments'],polluted_points=face['polluted_points'],first_observed_deficit=r['first_observed_failure_stage'],terminal_failure_category=category,interval_from=start,interval_to=end,last_potential_adequate=last['adequate_same_type_support'] if last else None,last_potential_high_coverage_versions=last['high_coverage_same_type_explanations'] if last else None,max_potential_high_coverage_versions=max([s['high_coverage_same_type_explanations'] for s in potential] or [0]),wrong_type_matched=face['pred']>=0 and not face['correct_type'],first_unique_causal_stage=None,causal_status='unknown unless a separately bounded code/transition witness is attached; no unseen candidate absence inferred',research_topics=['B','C','D','F','G'] if potential else ['A','C','F'],support_prior_cause=False)
        rows.append(row)
    output=BASE/'formal_summary';output.mkdir(exist_ok=True)
    write_csv(output/'current_primary_failures.csv',rows,list(rows[0]))
    summary=dict(current_primary_incomplete_occurrences=len(rows),distinct_current_scene_gt_faces=len({(r['scene'],r['gt']) for r in rows}),by_experiment_profile=dict(collections.Counter(r['experiment']+'/'+r['profile'] for r in rows)),terminal_categories=dict(collections.Counter(r['terminal_failure_category'] for r in rows)),first_observed_counts=dict(collections.Counter(r['first_observed_deficit'] for r in rows)),wrong_type_matched=sum(r['wrong_type_matched'] for r in rows),unmatched=sum(r['matched_prediction']<0 for r in rows),coverage_below95=sum(r['coverage']<.95 for r in rows),purity_below95=sum(r['purity']<.95 for r in rows),fragmented=sum(r['fragments']>1 for r in rows),high_coverage_potential_versions_ge2=sum((r['last_potential_high_coverage_versions'] or 0)>=2 for r in rows),any_stage_high_coverage_potential_versions_ge2=sum(r['max_potential_high_coverage_versions']>=2 for r in rows),causal_unknown=len(rows),support_prior_active=False)
    write_text(output/'summary.json',json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    # Evidence source is single-edit JSON; historical findings remain, add
    # current evidence and an explicit remaining-gap statement for every A-I.
    matrix=json.loads(subprocess.check_output(['git','-c','safe.directory='+Path.cwd().as_posix(),'show','56fafb174557c72a958ea75deb28a07857f607fa:docs/artifacts/round03/strategy_evidence.json']).decode('utf-8'))
    findings={
      'A':('第02轮B的86组程序配对最小样本、生成状态及sampled参数全部一致；accepted阈值/支持/score仍可在重拟合后改变。','已接入完整B生成生命周期；缺逐面完整早期支持/内部法向记录，不能把filtered或无见证当从未生成。'),
      'B':('正式428运行已形成1020逐面配对，存在完整面交换；recommended的joint_support_prior=0，不能把旧数量滞后直接归为活跃支持先验抢占。','已接入全部保留排他阶段；缺逐点最佳/次优代价与逐退休ledger，竞争区间有证据但唯一竞争因果仍未知。'),
      'C':('A固定accepted的scene100三个种子在两配置均损失1面；同accepted/selected且joint_0开始分歧，失败回退保留旧门槛是明确关联机制。2220条回退验收均合法且未改门槛。','已接入每轮参数/阈值和回退记录；修复质量退化不应撤销合法性修复，单项反事实与独立proposal成本仍未测试。'),
      'D':(f'当前保留范围内有{len(rows)}次大型面不完整，污染、覆盖不足和碎片分别保存；潜在生长支持与实际排他结果严格分开。','已接入模型级阶段覆盖/污染；原始中间点身份已清理，post-connectivity单独快照仍缺，不能细分每个边界转移。'),
      'E':('B的86组配对法向修复后无剩余无效法向，未触发新增三点分支；独立探针由0增至1181个三点sampled平面，正常100种子RNG保持一致。','这是有效性和执行路径证据，不是内部法向角误差/边界混合精度证据；不重算法向补写历史前端。'),
      'F':('正式最终类型、同类型潜在见证与Hungarian配对分开统计，低残差不替代正确类型；未匹配面不伪装为已证实类型转换。','已接入最终类型和模型阶段；缺唯一参数版本lineage与逐类型cost分解，曲率信号因果仍需独立诊断。'),
      'G':(f'当前不完整面中{summary["any_stage_high_coverage_potential_versions_ge2"]}条在某个潜在阶段存在至少两个同类型高覆盖解释；这只是重复解释见证，duplicate_competition保持null。','已接入完整模型级潜在覆盖；缺唯一父子版本及具体点抢占ledger，不按audit_id继承或传递闭包强判同实例。'),
      'H':('100个点云和Pixel Map从原始渲染恢复且SHA256一致；A仍缺236个未覆盖组合。输入一致性修复不是坐标平移/精度不变性的实验证明。','已核对输入/像素/程序指纹；本轮未做重新采样、坐标变换或float/double对照，数值精度风险仍未知。'),
      'I':('正式逐面参数误差与真实支持RMSE已接入，保留第02轮mm/rad；通用native接入仍用输入单位/degrees，禁止静默混用。','支持和类型有变化的配对不能解释为纯LM精度差；没有新固定支持拟合、协方差覆盖率或初始化实验。')}
    for row in matrix:
        known,gap=findings[row['strategy']]
        row['confirmed_problems']+=' 第02轮正式接入：'+known
        row['evidence_strength']+=' 当前正式证据只覆盖A的64/300组合与B的43组合，不提升为完整100场景质量验收。'
        row['requires_round02']=gap
        row['evidence_files']+=['docs/CORRECTNESS_PAIRED_REGRESSION.md','docs/ROUND03_FORMAL_FAILURE_ATTRIBUTION.md','docs/artifacts/round03_integration/summary.json']
    write_text(output/'strategy_evidence_updated.json',json.dumps(matrix,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
