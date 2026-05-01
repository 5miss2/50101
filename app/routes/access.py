from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_required, current_user
from datetime import datetime, timedelta
from sqlalchemy import and_
from app import db
from app.models import User, Card, AccessDoor, AccessAuthorization, AccessLog, SystemLog
from app.routes.main import admin_required

access = Blueprint('access', __name__)

def log_action(action, details, level='info'):
    log = SystemLog(
        level=level,
        module='门禁管理',
        action=action,
        user_id=current_user.id,
        ip_address=request.remote_addr,
        details=details
    )
    db.session.add(log)
    db.session.commit()

@access.route('/doors')
@login_required
def doors():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    building = request.args.get('building', '')
    
    query = AccessDoor.query
    if search:
        query = query.filter(
            AccessDoor.name.contains(search) |
            AccessDoor.door_code.contains(search) |
            AccessDoor.location.contains(search)
        )
    if building:
        query = query.filter(AccessDoor.building == building)
    
    doors = query.order_by(AccessDoor.building, AccessDoor.floor, AccessDoor.name).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    buildings = db.session.query(AccessDoor.building).distinct().all()
    buildings = [b[0] for b in buildings if b[0]]
    
    return render_template('access/doors.html', doors=doors, search=search, 
                           building=building, buildings=buildings)

@access.route('/door/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_door():
    if request.method == 'POST':
        door_code = request.form.get('door_code')
        name = request.form.get('name')
        location = request.form.get('location')
        building = request.form.get('building')
        floor = request.form.get('floor')
        device_info = request.form.get('device_info')
        
        if AccessDoor.query.filter_by(door_code=door_code).first():
            flash('门控编号已存在', 'danger')
            return redirect(url_for('access.create_door'))
        
        door = AccessDoor(
            door_code=door_code,
            name=name,
            location=location,
            building=building,
            floor=floor,
            status='active',
            device_info=device_info
        )
        
        db.session.add(door)
        db.session.commit()
        
        log_action('创建门控', f'创建门控：{name}，编号：{door_code}')
        flash('门控创建成功', 'success')
        
        return redirect(url_for('access.doors'))
    
    return render_template('access/door_form.html', door=None)

@access.route('/door/<int:door_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_door(door_id):
    door = AccessDoor.query.get_or_404(door_id)
    
    if request.method == 'POST':
        door.name = request.form.get('name')
        door.location = request.form.get('location')
        door.building = request.form.get('building')
        door.floor = request.form.get('floor')
        door.device_info = request.form.get('device_info')
        door.status = request.form.get('status', 'active')
        
        db.session.commit()
        log_action('编辑门控', f'编辑门控：{door.name}')
        flash('门控信息更新成功', 'success')
        
        return redirect(url_for('access.doors'))
    
    return render_template('access/door_form.html', door=door)

@access.route('/authorizations')
@login_required
def authorizations():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    door_id = request.args.get('door_id', 0, type=int)
    
    query = AccessAuthorization.query.join(Card).join(AccessDoor)
    
    if current_user.has_role('admin'):
        if search:
            query = query.join(User).filter(
                User.name.contains(search) |
                Card.card_number.contains(search) |
                AccessDoor.name.contains(search)
            )
    else:
        query = query.filter(Card.user_id == current_user.id)
    
    if door_id:
        query = query.filter(AccessAuthorization.door_id == door_id)
    
    authorizations = query.order_by(AccessAuthorization.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    doors = AccessDoor.query.filter_by(status='active').all()
    
    return render_template('access/authorizations.html', authorizations=authorizations,
                           search=search, door_id=door_id, doors=doors)

@access.route('/authorize', methods=['GET', 'POST'])
@login_required
@admin_required
def authorize():
    if request.method == 'POST':
        card_id = request.form.get('card_id', type=int)
        door_ids = request.form.getlist('door_ids')
        start_time = request.form.get('start_time')
        end_time = request.form.get('end_time')
        
        card = Card.query.get_or_404(card_id)
        
        if not card.is_active():
            flash('卡片状态异常，无法授权', 'danger')
            return redirect(url_for('access.authorize'))
        
        start_dt = datetime.strptime(start_time, '%Y-%m-%dT%H:%M') if start_time else datetime.utcnow()
        end_dt = None
        if end_time:
            end_dt = datetime.strptime(end_time, '%Y-%m-%dT%H:%M')
        
        authorized_count = 0
        for door_id in door_ids:
            door = AccessDoor.query.get(door_id)
            if not door:
                continue
            
            existing = AccessAuthorization.query.filter_by(
                card_id=card_id, door_id=door_id
            ).first()
            
            if existing:
                existing.is_active = True
                existing.start_time = start_dt
                existing.end_time = end_dt
                existing.authorized_by = current_user.id
            else:
                auth = AccessAuthorization(
                    card_id=card_id,
                    door_id=door_id,
                    authorized_by=current_user.id,
                    start_time=start_dt,
                    end_time=end_dt,
                    is_active=True
                )
                db.session.add(auth)
            authorized_count += 1
        
        db.session.commit()
        log_action('门禁授权', f'为卡片 {card.card_number} 授权 {authorized_count} 个门控')
        flash(f'授权成功！共授权 {authorized_count} 个门控', 'success')
        
        return redirect(url_for('access.authorizations'))
    
    cards = Card.query.filter_by(status='active', is_lost=False).all()
    doors = AccessDoor.query.filter_by(status='active').all()
    
    return render_template('access/authorize_form.html', cards=cards, doors=doors)

@access.route('/authorization/<int:auth_id>/revoke', methods=['POST'])
@login_required
@admin_required
def revoke_authorization(auth_id):
    auth = AccessAuthorization.query.get_or_404(auth_id)
    auth.is_active = False
    
    db.session.commit()
    log_action('撤销授权', f'撤销授权：卡片 {auth.card.card_number} - 门控 {auth.door.name}')
    flash('授权已撤销', 'success')
    
    return redirect(url_for('access.authorizations'))

@access.route('/logs')
@login_required
def access_logs():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    search = request.args.get('search', '')
    door_id = request.args.get('door_id', 0, type=int)
    status = request.args.get('status', '')
    
    query = AccessLog.query
    
    if current_user.has_role('admin'):
        if search:
            query = query.join(Card).join(User).filter(
                User.name.contains(search) |
                Card.card_number.contains(search)
            )
    else:
        query = query.filter(AccessLog.user_id == current_user.id)
    
    if door_id:
        query = query.filter(AccessLog.door_id == door_id)
    if status:
        query = query.filter(AccessLog.status == status)
    
    logs = query.order_by(AccessLog.access_time.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    doors = AccessDoor.query.filter_by(status='active').all()
    
    return render_template('access/logs.html', logs=logs, search=search,
                           door_id=door_id, status=status, doors=doors)

@access.route('/api/verify-access', methods=['POST'])
def api_verify_access():
    data = request.get_json()
    card_number = data.get('card_number')
    door_code = data.get('door_code')
    device_id = data.get('device_id')
    
    if not card_number or not door_code:
        return jsonify({'success': False, 'message': '参数缺失'}), 400
    
    card = Card.query.filter_by(card_number=card_number).first()
    door = AccessDoor.query.filter_by(door_code=door_code).first()
    
    access_log = AccessLog(
        card_id=card.id if card else None,
        user_id=card.user_id if card else None,
        door_id=door.id if door else None,
        access_time=datetime.utcnow(),
        access_type='刷卡',
        device_id=device_id
    )
    
    if not card or not card.is_active():
        access_log.status = 'failed'
        access_log.reason = '卡片无效或已挂失'
        db.session.add(access_log)
        db.session.commit()
        return jsonify({'success': False, 'message': '卡片无效或已挂失'}), 403
    
    if not door or door.status != 'active':
        access_log.status = 'failed'
        access_log.reason = '门控设备无效'
        db.session.add(access_log)
        db.session.commit()
        return jsonify({'success': False, 'message': '门控设备无效'}), 403
    
    authorization = AccessAuthorization.query.filter_by(
        card_id=card.id, door_id=door.id, is_active=True
    ).first()
    
    if not authorization:
        access_log.status = 'failed'
        access_log.reason = '无门禁权限'
        db.session.add(access_log)
        db.session.commit()
        return jsonify({'success': False, 'message': '无门禁权限'}), 403
    
    now = datetime.utcnow()
    if authorization.end_time and now > authorization.end_time:
        access_log.status = 'failed'
        access_log.reason = '授权已过期'
        db.session.add(access_log)
        db.session.commit()
        return jsonify({'success': False, 'message': '授权已过期'}), 403
    
    access_log.status = 'success'
    db.session.add(access_log)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'message': '开门成功',
        'user_name': card.user.name,
        'card_number': card.card_number
    })
