/*
 * A window's live picture, exactly as the Task Manager makes its previews
 * (plasma-desktop applets/taskmanager/qml/PipeWireThumbnail.qml).
 */
import QtQuick
import org.kde.pipewire as PipeWire
import org.kde.taskmanager as TaskManager

PipeWire.PipeWireSourceItem {
    id: source
    property string uuid: ""
    nodeId: request.nodeId

    TaskManager.ScreencastingRequest {
        id: request
        uuid: source.uuid
    }
}
