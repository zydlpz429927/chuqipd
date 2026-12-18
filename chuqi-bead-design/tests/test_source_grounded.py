"""初柒：实际错格的最小复现——原图全金，不能因为修补清单改为红。"""
from pathlib import Path
import copy,json,sys,tempfile,unittest
import subprocess
from PIL import Image,ImageDraw

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'modules'))
from source_grounded import empty_mask,voted_matrix,unsupported_cells,preserve_source_feature,uniform_conflicts
from stroke_projection import stroke_summary
from render_construction import render_construction,verify_construction
from image_to_bead_matrix import build_matrix,export,render_pattern_preview,matrix_fingerprint
from verify_delivery import verify,sha
from review_detail_regions import write_detail_review
from test_region_review import complete_fixture


class SourceGrounded(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name);self.source=self.dir/'source.png';self.db=self.dir/'db.json'
        self.db.write_text(json.dumps({'records':[{'色号':'G','附件底色HEX':'#FFCC33'},{'色号':'R','附件底色HEX':'#CC0011'},{'色号':'W','附件底色HEX':'#FFFFFF'},{'色号':'B','附件底色HEX':'#111111'}]}),encoding='utf-8')
        Image.new('RGB',(16,16),'#FFCC33').save(self.source)

    def base(self):return voted_matrix(self.source,self.db,4,4,allowed_codes=['G','R','W','B'])

    def test_gold_source_does_not_grow_red_holes(self):
        matrix=self.base()
        self.assertTrue(all(c['code']=='G' for row in matrix for c in row))

    def test_manual_red_inside_gold_is_reported(self):
        base=self.base();changed=copy.deepcopy(base);changed[2][2]['code']='R'
        issue=unsupported_cells(changed,base)
        self.assertEqual((issue[0]['row'],issue[0]['col'],issue[0]['source_support']),(3,3,0))

    def test_main_entry_can_use_vote_without_manual_roles(self):
        actual=build_matrix(self.source,self.db,4,4,sampling='palette_vote')
        self.assertEqual(matrix_fingerprint(actual),matrix_fingerprint(self.base()))

    def test_area_vote_preserves_majority_instead_of_averaging_to_new_color(self):
        im=Image.new('RGB',(8,4),'#FFCC33');ImageDraw.Draw(im).rectangle((0,0,5,3),fill='#CC0011');im.save(self.source)
        matrix=voted_matrix(self.source,self.db,1,1,fit='stretch')
        self.assertEqual(matrix[0][0]['code'],'R')
        self.assertGreater(matrix[0][0]['source_support']['R'],.7)

    def test_border_white_keeps_enclosed_white_face(self):
        im=Image.new('RGBA',(12,12),'white');ImageDraw.Draw(im).rectangle((3,3,8,8),fill='#111111');ImageDraw.Draw(im).rectangle((4,4,7,7),fill='white')
        mask=empty_mask(im,{'mode':'border_nearwhite'})
        self.assertEqual(mask.getpixel((0,0)),255)
        self.assertEqual(mask.getpixel((5,5)),0)

    def test_all_white_policy_opens_cutout_holes(self):
        im=Image.new('RGBA',(12,12),'#CC0011');ImageDraw.Draw(im).rectangle((4,4,7,7),fill='white')
        mask=empty_mask(im,{'mode':'all_nearwhite'})
        self.assertEqual(mask.getpixel((5,5)),255)
        self.assertEqual(mask.getpixel((0,0)),0)

    def test_background_does_not_ignore_true_alpha(self):
        im=Image.new('RGBA',(4,4),(0,0,0,0))
        self.assertEqual(empty_mask(im,{'mode':'all_nearwhite'}).getpixel((1,1)),255)

    def test_wrong_white_seed_cannot_erase_gold(self):
        im=Image.new('RGBA',(8,8),'#FFCC33')
        with self.assertRaisesRegex(ValueError,'不在指定近白区域'):
            empty_mask(im,{'mode':'border_nearwhite','extra_white_seeds':[[4,4]]})

    def test_seed_only_removes_its_connected_white_component(self):
        im=Image.new('RGBA',(12,6),'#111111');ImageDraw.Draw(im).rectangle((1,1,4,4),fill='white');ImageDraw.Draw(im).rectangle((7,1,10,4),fill='white')
        mask=empty_mask(im,{'mode':'border_nearwhite','extra_white_seeds':[[2,2]]})
        self.assertEqual(mask.getpixel((2,2)),255)
        self.assertEqual(mask.getpixel((8,2)),0)

    def test_rendered_files_and_fake_pass_cannot_hide_source_unsupported_patch(self):
        baseline=self.base();changed=copy.deepcopy(baseline)
        changed[2][2].update(code='R',matched_hex='#CC0011')
        prov={'source_sha256':sha(self.source),'database_sha256':sha(self.db),'sampling':'palette_vote','fit':'contain','allowed_codes':['G','R','W','B'],'background':None,'quantization_colors':128}
        csvp,jsonp,_=export(changed,self.dir,provenance=prov)
        png=render_pattern_preview(changed,self.dir,scale=2)
        proof=self.dir/'proof.png';Image.new('RGB',(4,4),'white').save(proof)
        review=self.dir/'review.json'
        review.write_text(json.dumps({'source_sha256':sha(self.source),'final_matrix_sha256':matrix_fingerprint(changed),'pattern_sha256':sha(png),'source_original_confirmed':True,'reviewed_by':'synthetic_not_real_artwork','required_feature_ids':['text'],'features':[{'id':'text','status':'passed','source_observation':'合成色块','source_region':[0,0,16,16],'evidence':{'path':'proof.png','sha256':sha(proof)}}]}),encoding='utf-8')
        report=verify(jsonp,csvp,png,self.source,self.db,review)
        self.assertEqual(report['status'],'blocked')
        self.assertIn('没有足够原图颜色依据',report['errors'][0])

    def test_zero_support_feature_cannot_invent_a_red_line(self):
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'不存在的红线','source_region':[0,0,16,16],'codes':['R'],'min_support':.12})
        self.assertEqual(matrix_fingerprint(base),matrix_fingerprint(fixed))

    def test_real_thin_source_feature_projects_only_where_it_exists(self):
        im=Image.new('RGB',(16,16),'#FFCC33');ImageDraw.Draw(im).line((1,0,1,15),fill='#CC0011');im.save(self.source)
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'实际红线','source_region':[0,0,16,16],'codes':['R'],'min_support':.12})
        self.assertTrue(all(row[0]['code']=='R' for row in fixed))
        self.assertTrue(all(c['code']=='G' for row in fixed for c in row[1:]))
        self.assertFalse(unsupported_cells(fixed,base))

    def test_feature_cannot_override_cells_outside_declared_source_roi(self):
        im=Image.new('RGB',(16,16),'#FFCC33');ImageDraw.Draw(im).line((1,0,1,15),fill='#CC0011');im.save(self.source)
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'实际红线','source_region':[0,0,4,4],'codes':['R'],'min_support':.12})
        self.assertEqual(fixed[0][0]['code'],'R')
        self.assertTrue(all(fixed[y][0]['code']=='G' for y in range(1,4)))

    def test_hairline_below_ten_percent_preserved_at_same_dimensions(self):
        image = Image.new("RGB", (240,160), "#FFCC33")
        ImageDraw.Draw(image).line((10,45,229,45),fill="#111111",width=1)
        image.save(self.source)
        old = voted_matrix(self.source,self.db,12,8)
        self.assertTrue(all(c["code"] == "G" for row in old for c in row))
        policy = {"regions":[{"name":"极细描边","source_region":[10,44,230,46],"seed":[100,45]}]}
        new = voted_matrix(self.source,self.db,12,8,stroke_policy=policy)
        self.assertEqual([c["code"] for c in new[2]], ["B"]*12)
        self.assertTrue(all(c["code"]=="G" for y,row in enumerate(new) if y!=2 for c in row))
        self.assertEqual(stroke_summary(new)["restored_cells"],12)
        self.assertTrue(all(c["source_support"]["B"]<.10 for c in new[2]))
        self.assertTrue(unsupported_cells(new,old))
        self.assertFalse(unsupported_cells(new,new))
        changed = copy.deepcopy(new)
        changed[2][3]["code"] = "G"
        self.assertTrue(uniform_conflicts(changed,new))
        changed[0][0].update(code="B",stroke_source_pixels=99,stroke_required_code="B")
        self.assertTrue(unsupported_cells(changed,new))

        policy_file = self.dir/"strokes.json"
        policy_file.write_text(json.dumps(policy),encoding="utf-8")
        command=[sys.executable,"-X","utf8",str(ROOT/"modules/image_to_bead_matrix.py"),
                 "--image",str(self.source),"--database",str(self.db),"--cols","12","--rows","8",
                 "--sampling","palette_vote","--stroke-policy",str(policy_file),"--out",str(self.dir)]
        rendered=json.loads(subprocess.run(command,capture_output=True,check=True).stdout)
        matrix, csv_path, preview=map(Path,(rendered["json"],rendered["csv"],rendered["pattern_preview"]))
        review=self.dir/"review.json"
        detail=write_detail_review(new,self.dir/"detail",artwork=self.source)
        complete_fixture(detail)
        review.write_text(json.dumps({
            "source_sha256":sha(self.source),"pattern_sha256":sha(preview),
            "final_matrix_sha256":rendered["matrix_sha256"],"source_original_confirmed":True,
            "detail_review":str(detail),
            "reviewed_by":"合成回归","required_feature_ids":["line"],
            "features":[{"id":"line","status":"passed","source_region":[10,44,230,46],
                         "source_observation":"原图一像素细线","result_observation":"目标12格连续色线",
                         "evidence":{"path":preview.name,"sha256":sha(preview)}}]
        }),encoding="utf-8")
        result=verify(matrix,csv_path,preview,self.source,self.db,review)
        self.assertEqual(result["status"],"scoped_checks_passed")
        self.assertEqual(result["stroke_review"]["restored_cells"],12)
        font=Path("C:/Windows/Fonts/msyh.ttc")
        if font.is_file():
            from prepare_construction import prepare
            with self.assertRaisesRegex(ValueError,"逐区放大"):
                prepare(matrix,self.db,self.dir/"not_reviewed","TEST",board_size=(6,4),font=font)
            gate=self.dir/"gate.json"
            gate.write_text(json.dumps(result),encoding="utf-8")
            boards=prepare(matrix,self.db,self.dir/"boards","TEST",board_size=(6,4),font=font,review_report=gate)
            self.assertEqual(sum(board["checked_cells"] for board in boards["boards"]),96)

    def test_diagonal_ink_follows_source_and_preserves_real_gap(self):
        image = Image.new("RGB",(160,160),"#FFCC33")
        pen = ImageDraw.Draw(image)
        pen.line((20,20,79,79),fill="#111111",width=1)
        pen.line((100,100,139,139),fill="#111111",width=1)
        image.save(self.source)
        policy={"regions":[
            {"name":"第一段","source_region":[20,20,80,80],"seed":[20,20]},
            {"name":"第二段","source_region":[100,100,140,140],"seed":[100,100]},
        ]}
        new=voted_matrix(self.source,self.db,8,8,stroke_policy=policy)
        self.assertEqual({(y,x) for y,row in enumerate(new) for x,cell in enumerate(row) if cell["code"]=="B"},
                         {(1,1),(2,2),(3,3),(5,5),(6,6)})

    def test_two_strokes_in_one_cell_flagged_instead_of_overwriting(self):
        image=Image.new("RGB",(160,80),"#FFCC33")
        pen=ImageDraw.Draw(image)
        pen.line((20,23,139,23),fill="#111111",width=1)
        pen.line((20,28,139,28),fill="#CC0011",width=1)
        image.save(self.source)
        policy={"regions":[
            {"name":"棕线","source_region":[20,23,140,24],"seed":[25,23]},
            {"name":"红线","source_region":[20,28,140,29],"seed":[25,28]},
        ]}
        matrix=voted_matrix(self.source,self.db,8,4,stroke_policy=policy)
        self.assertEqual(len(stroke_summary(matrix)["conflicts"]),6)
        self.assertTrue(all(c["code"]=="G" for row in matrix for c in row))

    def test_uniform_outline_shares_one_color_across_segments(self):
        colors = json.loads(self.db.read_text(encoding='utf-8'))
        colors['records'].append({'色号': 'B2', '附件底色HEX': '#151515'})
        self.db.write_text(json.dumps(colors), encoding='utf-8')
        image = Image.new('RGBA', (8, 4))
        draw = ImageDraw.Draw(image)
        draw.line((0, 1, 3, 1), fill='#111111')
        draw.line((4, 2, 7, 2), fill='#151515')
        image.save(self.source)
        raw = voted_matrix(self.source, self.db, 8, 4)
        self.assertEqual(raw[2][4]['code'], 'B2')
        policy = {'regions': [{'name': '上描边', 'source_region': [0, 0, 4, 4], 'seed': [0, 1]},
                              {'name': '下描边', 'source_region': [4, 0, 8, 4], 'seed': [4, 2],
                               'reference_pixel': [0, 1]}]}
        new = build_matrix(self.source, self.db, 8, 4, sampling='palette_vote', uniform_regions=policy)
        for y, row in enumerate(new):
            for x, cell in enumerate(row):
                self.assertEqual(cell['code'], 'B' if image.getpixel((x, y))[3] else 'EMPTY')

    def test_uniform_fill_cleans_near_color_but_keeps_protected_detail(self):
        colors = json.loads(self.db.read_text(encoding='utf-8'))
        colors['records'].append({'色号': 'G2', '附件底色HEX': '#FFCA30'})
        self.db.write_text(json.dumps(colors), encoding='utf-8')
        image = Image.new('RGB', (6, 4), '#FFCC33')
        image.putpixel((1, 1), (255, 202, 48))
        image.putpixel((3, 1), (255, 202, 48))
        image.putpixel((5, 1), (255, 255, 255))
        image.save(self.source)
        policy = {'regions': [{'name': '金色平涂', 'source_region': [0, 0, 6, 4], 'seed': [0, 0]}],
                  'protected_regions': [[3, 1, 4, 2]]}
        raw = voted_matrix(self.source, self.db, 6, 4)
        self.assertEqual(raw[1][1]['code'], 'G2')
        checked = voted_matrix(self.source, self.db, 6, 4, uniform_regions=policy)
        self.assertEqual([checked[1][x]['code'] for x in (1, 3, 5)], ['G', 'G2', 'W'])
        self.assertNotIn('uniform_required_code', checked[1][3])

    def test_uniform_policy_is_used_in_conversion_and_final_review(self):
        image = Image.new('RGB', (16, 16), '#FFCC33')
        ImageDraw.Draw(image).line((8, 8, 9, 8), fill='#CC0011')
        image.save(self.source)
        policy = {'regions': [{'name': '金色平涂', 'source_region': [0, 0, 16, 16], 'seed': [0, 0]}]}
        config = self.dir / 'uniform.json'
        config.write_text(json.dumps(policy), encoding='utf-8')
        command = [sys.executable, '-X', 'utf8', str(ROOT/'modules/image_to_bead_matrix.py'),
                   '--image', str(self.source), '--database', str(self.db), '--cols', '4', '--rows', '4',
                   '--sampling', 'palette_vote', '--out', str(self.dir), '--uniform-policy', str(config)]
        result = subprocess.run(command, capture_output=True, check=True)
        exported = json.loads(result.stdout)
        data = json.loads(Path(exported['json']).read_text(encoding='utf-8'))
        self.assertEqual(data['provenance']['uniform_regions'], policy)
        matrix = data['matrix']
        self.assertGreaterEqual(matrix[2][2]['source_support']['R'], .10)
        self.assertEqual(matrix[2][2]['uniform_required_code'], 'G')
        matrix[2][2].update(code='R', matched_hex='#CC0011')
        csv_path, json_path, _ = export(matrix, self.dir, provenance=data['provenance'])
        pattern = render_pattern_preview(matrix, self.dir)
        report = verify(json_path, csv_path, pattern, self.source, self.db, self.dir/'unused.json')
        self.assertEqual(report['status'], 'blocked')
        self.assertIn('平涂或描边混入其他色号', report['errors'][0])
        corrections = self.dir / 'corrections.json'
        corrections.write_text(json.dumps({
            'based_on_sha256': data['matrix_sha256'],
            'cells': [{'row': 3, 'col': 3, 'expected_code': 'G', 'code': 'R',
                       'feature': '合成邻色', 'reason': '故意改错验证拦截'}],
        }), encoding='utf-8')
        rejected = self.dir / 'rejected'
        command[command.index('--out') + 1] = str(rejected)
        result = subprocess.run(command + ['--corrections', str(corrections)], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('平涂或描边混入其他色号', result.stderr.decode('utf-8'))
        self.assertFalse(rejected.exists())

    def test_saved_chart_labels_and_colors_are_checked(self):
        font=Path('C:/Windows/Fonts/msyh.ttc')
        if not font.exists():self.skipTest('system CJK font not available')
        matrix=self.base();target=self.dir/'chart.png'
        geometry=render_construction(matrix,target,font,'TEST','合成测试',cell=36)
        self.assertEqual(verify_construction(matrix,target,geometry,font)['checked_cells'],16)
        with Image.open(target) as raw:changed=raw.copy()
        changed.putpixel((geometry['left']+5,geometry['top']+5),(1,2,3));changed.save(target)
        with self.assertRaisesRegex(ValueError,'第1行第1列'):
            verify_construction(matrix,target,geometry,font)

    def test_mixed_candidate_requires_review_of_current_preview(self):
        from prepare_construction import prepare

        image = Image.new('RGB', (16, 16))
        draw = ImageDraw.Draw(image)
        colors = ('#FFCC33', '#CC0011', '#FFFFFF', '#111111')
        for x in range(16):
            draw.line((x, 0, x, 15), fill=colors[x % len(colors)])
        image.save(self.source)
        command = [sys.executable, '-X', 'utf8', str(ROOT/'modules/image_to_bead_matrix.py'),
                   '--image', str(self.source), '--database', str(self.db), '--cols', '4', '--rows', '4',
                   '--sampling', 'palette_vote', '--out', str(self.dir), '--construction-font', 'unused.ttf']
        rendered = json.loads(subprocess.run(command, capture_output=True, check=True).stdout)
        self.assertEqual(rendered['source_mixing']['low_coverage_cells'], 16)
        self.assertEqual(rendered['delivery_status'], 'needs_pixel_approval')
        self.assertIsNone(rendered['construction'])

        pattern, matrix, csv_path = map(Path, (rendered['pattern_preview'], rendered['json'], rendered['csv']))
        review_path = self.dir/'review.json'
        review = {'source_sha256': sha(self.source), 'pattern_sha256': sha(pattern),
                  'final_matrix_sha256': rendered['matrix_sha256'], 'source_original_confirmed': True,
                  'reviewed_by': 'test', 'required_feature_ids': ['sample'], 'features': [
                      {'id': 'sample', 'status': 'passed', 'source_observation': '合成色条',
                       'result_observation': '测试混色审批', 'source_region': [0,0,16,16],
                       'evidence': {'path': pattern.name, 'sha256': sha(pattern)}}]}

        def check():
            review_path.write_text(json.dumps(review), encoding='utf-8')
            return verify(matrix, csv_path, pattern, self.source, self.db, review_path)

        self.assertIn('这一版的确认', check()['errors'][0])
        with self.assertRaisesRegex(ValueError, '同版报告'):
            prepare(matrix, self.db, self.dir/'failed', 'TEST', board_size=(4, 4), font='unused.ttf')
        review['pixel_preview_approval'] = {'matrix_sha256': rendered['matrix_sha256'],
                                            'pattern_sha256': 'stale', 'user_message': '测试批准'}
        self.assertEqual(check()['status'], 'blocked')
        review['pixel_preview_approval']['pattern_sha256'] = sha(pattern)
        detail=write_detail_review(json.loads(matrix.read_text(encoding="utf-8"))["matrix"],
                                   self.dir/"detail",artwork=self.source)
        complete_fixture(detail)
        review["detail_review"]=str(detail)
        report = check()
        self.assertEqual(report['status'], 'scoped_checks_passed')
        self.assertEqual(report['matrix_file_sha256'], sha(matrix))


if __name__=='__main__':unittest.main()
